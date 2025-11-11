from flask_socketio import emit, disconnect, leave_room, join_room
from flask_jwt_extended import decode_token
from extensions import socketio, db
from models import User, Message
from flask import request, session
from schemas import MessageSchema
import redis
import os

messages_schema = MessageSchema(many=True)

try:
    redis_url = os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')
    redis_client = redis.from_url(redis_url)
    redis_client.ping()
    print("Chat Events: 成功连接到 Redis (用于状态管理)")
except Exception as e:
    print(f"Chat Events: 连接到 Redis 失败: {e}")
    redis_client = None


def get_room_key(room_name):
    return f"room:{room_name}"


def broadcast_user_list(room_name):
    if not redis_client:
        return
    room_key = get_room_key(room_name)
    try:
        users_in_room_bytes = redis_client.hkeys(room_key)
        users_in_room = [user.decode('utf-8') for user in users_in_room_bytes]
        emit('update_user_list', {'users': users_in_room}, to=room_name)
    except Exception as e:
        print(f"广播用户列表失败 (Redis Hash): {e}")


def send_room_history(room_name):
    try:
        history_messages = db.session.query(Message) \
            .filter_by(room_name=room_name) \
            .order_by(Message.created_at.asc()) \
            .limit(50).all()
        serialized_messages = messages_schema.dump(history_messages)
        emit('load_history', serialized_messages)
        print(f"已向客户端发送 {room_name} 房间的 {len(serialized_messages)} 条历史记录")
    except Exception as e:
        print(f"加载 {room_name} 房间历史失败: {e}")


@socketio.on('connect')
def handle_connect():
    if not redis_client:
        print("连接失败：Redis 未连接")
        emit('auth_error', {'error': '服务器内部错误：无法连接到状态服务器'})
        disconnect()
        return False

    token = request.args.get('token')
    if not token:
        print("连接失败：缺少 token")
        emit('auth_error', {'error': '连接失败：缺少认证Token'})
        disconnect()
        return False

    try:
        decoded_token = decode_token(token)
        user_id = decoded_token['sub']
        user = User.query.get(user_id)
        if not user:
            print("连接失败，没有这个user")
            emit('auth_error', {'error': '认证失败：用户不存在'})
            disconnect()
            return False

        session['user_id'] = user_id
        session['username'] = user.username
        session['current_room'] = 'lobby'

        print(f"客户端 (User: {user.username}) 连接成功！(SID: {request.sid})")

        join_room('lobby')
        emit('response', {'data': f'认证成功，{user.username} 欢迎你进入lobby房间！'})

        room_key = get_room_key('lobby')
        username = user.username
        new_count = redis_client.hincrby(room_key, username, 1)

        if new_count == 1:
            emit('server_broadcast', {
                'username': '系统',
                'message': f'"{username}" 加入了 lobby 房间。'
            }, to='lobby')

        broadcast_user_list('lobby')
        send_room_history('lobby')

    except Exception as e:
        print(f"Token 验证失败: {e}")
        emit('auth_error', {'error': 'Token 无效或已过期，请重新登录'})
        disconnect()
        return False


@socketio.on('join_room')
def handle_join_room(json_data):
    if not redis_client: return
    username = session.get('username')
    if not username: return

    new_room = json_data.get('room')
    if not new_room: return

    old_room = session.get('current_room', 'lobby')
    if old_room == new_room: return

    leave_room(old_room)
    join_room(new_room)
    session['current_room'] = new_room

    old_room_key = get_room_key(old_room)
    old_count = redis_client.hincrby(old_room_key, username, -1)
    if old_count <= 0:
        print(f"用户 {username} (完全) 离开了 {old_room}")
        redis_client.hdel(old_room_key, username)
        emit('server_broadcast', {
            'username': '系统',
            'message': f'"{username}" 离开了 {old_room} 房间。'
        }, to=old_room)
    broadcast_user_list(old_room)

    new_room_key = get_room_key(new_room)
    new_count = redis_client.hincrby(new_room_key, username, 1)
    if new_count == 1:
        print(f"用户 {username} (首次) 加入了 {new_room}")
        emit('server_broadcast', {
            'username': '系统',
            'message': f'"{username}" 加入了 {new_room} 房间。'
        }, to=new_room)
    broadcast_user_list(new_room)

    print(f"用户 {username} 从 {old_room} 切换到了 {new_room}")

    send_room_history(new_room)


@socketio.on('client_message')
def handle_client_message(json_data):
    username = session.get('username')
    user_id = session.get('user_id')
    current_room = session.get('current_room')

    if not username or not user_id or not current_room:
        return

    message_text = json_data.get('data', 'Nothing there.')

    try:
        new_message = Message(
            user_id=user_id,
            content=message_text,
            room_name=current_room
        )
        db.session.add(new_message)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"存入数据库失败: {e}")
        return

    response_data = {
        'username': username,
        'message': message_text
    }
    emit('server_broadcast', response_data, to=current_room, skip_sid=request.sid)


@socketio.on('disconnect')
def handle_disconnect():
    if not redis_client: return
    username = session.get('username')
    current_room = session.get('current_room')

    if username and current_room:
        room_key = get_room_key(current_room)
        new_count = redis_client.hincrby(room_key, username, -1)
        print(f"客户端 (User: {username}) 从 {current_room} 断开连接。新计数值: {new_count}")

        if new_count <= 0:
            print(f"用户 {username} (完全) 离开了 {current_room}")
            redis_client.hdel(room_key, username)
            emit('server_broadcast', {
                'username': '系统',
                'message': f'"{username}" 离开了 {current_room} 房间。'
            }, to=current_room)

        broadcast_user_list(current_room)
    else:
        print(f"客户端 (User: 未知, SID: {request.sid}) 已断开连接。")


@socketio.on('start_typing')
def handle_start_typing():
    username = session.get('username')
    current_room = session.get('current_room')
    if not username or not current_room:
        return
    emit('user_is_typing',
         {'username': username, 'is_typing': True},
         to=current_room,
         skip_sid=request.sid)


@socketio.on('stop_typing')
def handle_stop_typing():
    username = session.get('username')
    current_room = session.get('current_room')
    if not username or not current_room:
        return
    emit('user_is_typing',
         {'username': username, 'is_typing': False},
         to=current_room,
         skip_sid=request.sid)