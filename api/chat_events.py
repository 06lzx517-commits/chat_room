from flask_socketio import emit, disconnect, leave_room, join_room
from flask_jwt_extended import decode_token
from extensions import socketio, db
from models import User, Message, Room  # ⬅️ 【V2】导入 Room
from flask import request, session
from schemas import MessageSchema
import redis
import os
import logging
import jwt
from sqlalchemy.exc import SQLAlchemyError  # ⬅️ 【V4】导入 SQLAlchemyError

logger = logging.getLogger(__name__)

messages_schema = MessageSchema(many=True)

try:
    redis_url = os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')
    redis_client = redis.from_url(redis_url)
    redis_client.ping()
    logger.info("Chat Events: 成功连接到 Redis (用于状态管理)")
except Exception as e:
    logger.error(f"Chat Events: 连接到 Redis 失败: {e}", exc_info=True)
    redis_client = None


# --- 辅助函数：获取或创建房间 ---
def get_or_create_room(room_name):
    """
    根据房间名查找房间。如果不存在，则创建并返回该房间。
    """
    try:
        room = db.session.query(Room).filter_by(name=room_name).first()
        if room:
            return room
        else:
            logger.info(f"创建新房间: {room_name}")
            new_room = Room(name=room_name)
            db.session.add(new_room)
            db.session.commit()
            return new_room
    except Exception as e:
        db.session.rollback()
        logger.error(f"获取或创建房间 {room_name} 失败: {e}", exc_info=True)
        return None


def get_room_key(room_name):
    """(不变) V3 - Redis Key"""
    return f"room:{room_name}"


def broadcast_user_list(room_name):
    """(不变) V3 - Redis Hash 广播"""
    if not redis_client: return
    room_key = get_room_key(room_name)
    try:
        users_in_room_bytes = redis_client.hkeys(room_key)
        users_in_room = [user.decode('utf-8') for user in users_in_room_bytes]
        emit('update_user_list', {'users': users_in_room}, to=room_name)
    except Exception as e:
        logger.error(f"广播用户列表失败 (Redis Hash): {e}", exc_info=True)


# --- 【V2】修改：按 room_id 查询 ---
def send_room_history(room_name):
    """
    按 room_name 查找 room_id，再按 room_id 查询历史
    """
    try:
        room = db.session.query(Room).filter_by(name=room_name).first()
        if not room:
            logger.warning(f"尝试加载不存在的房间 '{room_name}' 的历史")
            emit('load_history', [])
            return

        history_messages = db.session.query(Message) \
            .filter_by(room_id=room.id) \
            .order_by(Message.created_at.asc()) \
            .limit(50).all()

        serialized_messages = messages_schema.dump(history_messages)
        emit('load_history', serialized_messages)  # (只发给当前用户)
        logger.info(f"已向客户端发送 {room_name} (ID: {room.id}) 房间的 {len(serialized_messages)} 条历史记录")
    except Exception as e:
        logger.error(f"加载 {room_name} 房间历史失败: {e}", exc_info=True)


def get_or_create_private_room(user1_name, user2_name):
    """
    获取或创建一个唯一的私聊房间。
    房间名通过排序保证唯一性 (e.g., 'private:alice:bob')
    """
    # 排序来确保 'alice:bob' 和 'bob:alice' 得到同一个房间
    room_name = "private:" + ":".join(sorted([user1_name, user2_name]))

    # 复用我们 V2.0 的函数
    return get_or_create_room(room_name)

@socketio.on('connect')
def handle_connect():
    if not redis_client:
        logger.warning("连接失败：Redis 未连接")
        emit('auth_error', {'error': '服务器内部错误：无法连接到状态服务器'})
        disconnect()
        return False

    token = request.args.get('token')

    try:
        if not token:
            raise ValueError("缺少 Token")

        decoded_token = decode_token(token)
        user_id = decoded_token['sub']

        user = db.session.query(User).filter_by(id=user_id).first()
        if not user:
            raise ValueError("用户不存在")

        session['user_id'] = user_id
        session['username'] = user.username
        session['current_room'] = 'lobby'  # ⬅️ Session 里存的还是 room_name

        logger.info(f"客户端 (User: {user.username}) 连接成功！(SID: {request.sid})")

        join_room('lobby')
        emit('response', {'data': f'认证成功，{user.username} 欢迎你进入lobby房间！'})

        # --- 2. 【V2.0-PM 新增】加入自己的“私人收件箱” ---
        #    这允许其他人通过 emit(to=user.username) 来向我们发送私信
        join_room(user.username)
        logger.info(f"用户 {user.username} (SID: {request.sid}) 已加入 'inbox' 私人房间: {user.username}")

        # --- 确保 'lobby' 房间存在于数据库 ---
        lobby_room = get_or_create_room('lobby')
        if not lobby_room:
            logger.error("!!! 关键错误：无法获取或创建 'lobby' 房间")
            disconnect()
            return False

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

    except (jwt.exceptions.PyJWTError, ValueError, KeyError) as auth_err:
        logger.warning(f"认证失败: {auth_err}")
        emit('auth_error', {'error': f'认证失败: {auth_err}'})
        disconnect()
        return False

    except SQLAlchemyError as db_err:
        logger.error(f"连接时数据库失败: {db_err}", exc_info=True)
        emit('auth_error', {'error': '服务器内部错误，请稍后再试'})
        disconnect()
        return False
    except Exception as e:
        logger.error(f"连接时发生未知错误: {e}", exc_info=True)
        emit('auth_error', {'error': '服务器未知错误'})
        disconnect()
        return False


@socketio.on('join_room')
def handle_join_room(json_data):
    if not redis_client: return
    username = session.get('username')
    if not username: return

    new_room_name = json_data.get('room')
    if not new_room_name: return

    old_room_name = session.get('current_room', 'lobby')
    if old_room_name == new_room_name: return

    leave_room(old_room_name)
    join_room(new_room_name)
    session['current_room'] = new_room_name

    # --- 确保新房间存在于数据库 ---
    new_room_obj = get_or_create_room(new_room_name)
    if not new_room_obj:
        logger.error(f"!!! {username} 尝试加入一个无法被创建的房间: {new_room_name}")
        return

    # --- 处理旧房间 ---
    old_room_key = get_room_key(old_room_name)
    old_count = redis_client.hincrby(old_room_key, username, -1)
    if old_count <= 0:
        logger.info(f"用户 {username} (完全) 离开了 {old_room_name}")
        redis_client.hdel(old_room_key, username)
        emit('server_broadcast', {
            'username': '系统',
            'message': f'"{username}" 离开了 {old_room_name} 房间。'
        }, to=old_room_name)
    broadcast_user_list(old_room_name)

    # --- 处理新房间 ---
    new_room_key = get_room_key(new_room_name)
    new_count = redis_client.hincrby(new_room_key, username, 1)
    if new_count == 1:
        logger.info(f"用户 {username} (首次) 加入了 {new_room_name}")
        emit('server_broadcast', {
            'username': '系统',
            'message': f'"{username}" 加入了 {new_room_name} 房间。'
        }, to=new_room_name)
    broadcast_user_list(new_room_name)

    logger.info(f"用户 {username} 从 {old_room_name} 切换到了 {new_room_name}")

    send_room_history(new_room_name)


@socketio.on('client_message')
def handle_client_message(json_data):
    username = session.get('username')
    user_id = session.get('user_id')
    current_room_name = session.get('current_room')

    if not username or not user_id or not current_room_name:
        return

    message_text = json_data.get('data', 'Nothing there.')

    try:
        # --- 按 name 查找 room ---
        room = db.session.query(Room).filter_by(name=current_room_name).first()
        if not room:
            logger.error(f"消息保存失败：找不到房间 {current_room_name}")
            return

        # --- 使用 room_id 保存消息 ---
        new_message = Message(
            user_id=user_id,
            content=message_text,
            room_id=room.id
        )
        db.session.add(new_message)
        db.session.commit()

    except SQLAlchemyError as e:
        db.session.rollback()
        logger.error(f"存入数据库失败: {e}", exc_info=True)
        return

    response_data = {
        'username': username,
        'message': message_text
    }
    emit('server_broadcast', response_data, to=current_room_name, skip_sid=request.sid)

@socketio.on('private_message')
def handle_private_message(data):
    """
    处理客户端发送的私聊消息。
    data = { 'target_username': 'Bob', 'message': '你好' }
    """
    sender_username = session.get('username')
    sender_id = session.get('user_id')

    target_username = data.get('target_username')
    message_text = data.get('message')

    if not target_username or not message_text:
        logger.warning(f"{sender_username} 发送了无效的私聊消息")
        return

    try:
        # 1. 获取私聊房间 (用于存数据库)
        #    这会获取/创建 'private:Alice:Bob' 房间
        private_room = get_or_create_private_room(sender_username, target_username)
        if not private_room:
            logger.error(f"无法为 {sender_username} 和 {target_username} 创建私聊房间")
            return

        # 2. 将私聊消息存入数据库
        new_message = Message(
            user_id=sender_id,
            content=message_text,
            room_id=private_room.id  # ⬅️ 存入私聊房间的 ID
        )
        db.session.add(new_message)
        db.session.commit()

        # 3. 准备广播数据包
        message_data = {
            'from_username': sender_username,
            'to_username': target_username,
            'message': message_text,
            'created_at': new_message.created_at.isoformat()  # 包含时间戳
        }

        # 4. 【核心】发送私信

        # a. 发送给“目标用户”的收件箱
        #    (Bob 的所有标签页都会收到)
        emit('new_private_message', message_data, to=target_username)

        # b. 发送回“发送者”的收件箱
        #    (Alice 的“其他”标签页也会收到，用于同步)
        emit('new_private_message', message_data, to=sender_username)

        logger.info(f"私信: {sender_username} -> {target_username} (已存入 Room ID: {private_room.id})")

    except SQLAlchemyError as e:
        db.session.rollback()
        logger.error(f"私信存入数据库失败: {e}", exc_info=True)
    except Exception as e: #捕获其他类型的错误信息
        logger.error(f"处理私信失败: {e}", exc_info=True)

@socketio.on('disconnect')
def handle_disconnect():
    # ... (此函数不变，它只操作 Redis 和 session，V1/V2/V3/V4 对它没影响) ...
    # ... (它会使用 logger 打印日志) ...
    if not redis_client: return
    username = session.get('username')
    current_room = session.get('current_room')

    if username and current_room:
        room_key = get_room_key(current_room)
        new_count = redis_client.hincrby(room_key, username, -1)
        logger.info(f"客户端 (User: {username}) 从 {current_room} 断开连接。新计数值: {new_count}")

        if new_count <= 0:
            logger.info(f"用户 {username} (完全) 离开了 {current_room}")
            redis_client.hdel(room_key, username)
            emit('server_broadcast', {
                'username': '系统',
                'message': f'"{username}" 离开了 {current_room} 房间。'
            }, to=current_room)

        broadcast_user_list(current_room)
    else:
        logger.info(f"客户端 (User: 未知, SID: {request.sid}) 已断开连接。")


@socketio.on('start_typing')
def handle_start_typing():
    # ...
    emit('user_is_typing', ...)


@socketio.on('stop_typing')
def handle_stop_typing():
    # ...
    emit('user_is_typing', ...)