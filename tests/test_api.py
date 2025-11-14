def test_register(client):
    """测试注册功能"""
    response = client.post('/api/auth/register', json={
        'username': 'new_user',
        'password': 'password123'
    })
    assert response.status_code == 201
    assert '注册成功' in response.json['message']

def test_login_success(client):
    """测试登录成功"""
    # 先注册
    client.post('/api/auth/register', json={
        'username': 'login_user',
        'password': 'password123'
    })
    # 再登录
    response = client.post('/api/auth/login', json={
        'username': 'login_user',
        'password': 'password123'
    })
    assert response.status_code == 200
    assert 'access_token' in response.json # 验证是否返回了 Token

def test_login_fail(client):
    """测试密码错误"""
    client.post('/api/auth/register', json={
        'username': 'fail_user',
        'password': 'password123'
    })
    response = client.post('/api/auth/login', json={
        'username': 'fail_user',
        'password': 'wrong_password'
    })
    assert response.status_code == 401