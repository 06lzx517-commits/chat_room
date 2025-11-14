import pytest
from unittest.mock import patch, MagicMock

# 假设你的 User 模型在 models 里
from models import User, Room
from extensions import socketio


def test_socket_connection(app, auth_token, mock_redis):
    """测试 Socket.IO 连接"""

    # 【关键修复 1】强制把 chat_events 里的 redis_client 替换成我们的 mock 对象
    # 这样 handle_connect 里的 "if not redis_client" 检查才能通过
    with patch('chat_events.redis_client', mock_redis):
        # 【关键修复 2】确保 Token 对应的用户真的存在于数据库中
        # auth_token 通常只是一串字符串，我们需要确保 decode 出来的 user_id 在 DB 里有记录
        # (这里假设 auth_token fixture 已经创建了用户，如果没有，需要手动创建)
        # user = User(username='test_user', ...)
        # db.session.add(user); db.session.commit()

        socket_client = socketio.test_client(
            app,
            query_string=f'?token={auth_token}'
        )

        # 断言：连接成功
        assert socket_client.is_connected()

        # 断言：Redis 操作被调用 (注意：这里验证的是我们的 mock_redis)
        mock_redis.hincrby.assert_called()

        # 断言：收到响应
        received = socket_client.get_received()
        assert received[0]['name'] == 'response'
        assert '欢迎你' in received[0]['args'][0]['data']


def test_room_chat(app, auth_token, mock_redis):
    """测试发送群聊消息"""

    # 同样需要 Patch Redis，否则 join_room 里的 Redis 操作会报错或跳过
    with patch('chat_events.redis_client', mock_redis):
        socket_client = socketio.test_client(
            app,
            query_string=f'?token={auth_token}'
        )

        # 1. 加入房间
        socket_client.emit('join_room', {'room': 'gaming'})

        # 【关键检查】确保房间真的被创建了，防止后续逻辑因找不到房间而静默失败
        # 在测试环境中，有时需要手动 commit 确保可见性，或者直接查查看
        with app.app_context():
            room = Room.query.filter_by(name='gaming').first()
            assert room is not None, "房间没有被正确创建，导致后续发消息失败"

        # 2. 发送消息
        socket_client.emit('client_message', {'data': 'Hello World'})

        # 3. 获取消息
        received = socket_client.get_received()

        # 4. 验证广播
        # 过滤出 server_broadcast 事件
        broadcast_event = next((evt for evt in received if evt['name'] == 'server_broadcast'), None)

        # 如果这里失败，说明 handle_client_message 在数据库保存阶段出错了
        assert broadcast_event is not None, "未收到广播消息，可能是后端保存消息失败"
        assert broadcast_event['args'][0]['message'] == 'Hello World'