import pytest
import os
os.environ['FLASK_ENV'] = 'testing'
from app import create_app
from extensions import db, socketio
from unittest.mock import MagicMock, patch
import sys

# 确保能导入 app 模块
sys.path.append(os.getcwd())


@pytest.fixture(scope='module')
def app():
    """创建一个用于测试的 Flask App 实例"""
    app = create_app()

    # 【关键】覆盖配置：使用内存数据库，而不是真实的 MySQL
    app.config.update({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "test_secret_key"  # 测试用的密钥
    })

    # 在测试开始前创建表
    with app.app_context():
        db.create_all()
        yield app
        # 在测试结束后删除表
        db.session.remove()
        db.drop_all()


@pytest.fixture(scope='module')
def client(app):
    """创建一个 HTTP 测试客户端 (用于测试 /login, /register)"""
    return app.test_client()


@pytest.fixture(scope='function')
def mock_redis():
    """
    【高阶技巧】模拟 Redis
    我们要 'patch' (打补丁) 住 api.chat_events 里的 redis_client
    这样我们就不用真的开 Docker 了
    """
    with patch('api.chat_events.redis_client') as mock:
        # 让 mock 对象看起来像真的 Redis
        mock.hincrby.return_value = 1  # 假装连接数总是 1
        mock.hkeys.return_value = [b'test_user']  # 假装房间里有人
        yield mock


@pytest.fixture(scope='module')
def auth_token(client, app):
    """
    辅助函数：自动注册并登录一个用户，返回 Token
    这样我们在测试 Socket 时就不用每次都手写登录逻辑了
    """
    # 1. 注册
    client.post('/api/auth/register', json={
        'username': 'test_user',
        'password': 'password123'
    })
    # 2. 登录
    response = client.post('/api/auth/login', json={
        'username': 'test_user',
        'password': 'password123'
    })
    return response.json['access_token']