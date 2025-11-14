import os
from flask import Flask, render_template
from dotenv import load_dotenv
import logging
# 导入“未初始化”的插件
from extensions import db, migrate, jwt, socketio, ma
import sqlalchemy.pool

logging.basicConfig(
    level=logging.INFO,  # 设置日志级别为 INFO
    format='%(asctime)s - %(levelname)s - %(name)s - %(message)s (%(filename)s:%(lineno)d)', #%(...)s = 这是一个字符串变量。%(...)d = 这是一个整数变量。
    datefmt='%Y-%m-%d %H:%M:%S'
)

load_dotenv()

def create_app():
    app = Flask(__name__) # 1. 创建 App

    # 2. 加载配置
    app.config['SECRET_KEY'] = os.getenv('JWT_SECRET_KEY') # SocketIO 和 JWT 共用一个秘钥
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY')
    app.config['REDIS_URL'] = os.getenv('REDIS_URL')
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'poolclass': sqlalchemy.pool.NullPool}

    # 3. 初始化插件
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    # 传入 app，并使用 eventlet
    #message_queue的原理是Pub / Sub(发布 / 订阅)。它解决了“跨进程广播”的问题。
    #所有的emit（广播）都发布到Redis，所有的Python进程都从Redis
    #订阅消息。Redis充当了一个高速的  中央消息总线（MessageBus）
    #或“广播电台”，确保一个进程发出的消息，能被所有其他进程（以及它们连接的客户端）收到。
    is_testing = os.environ.get('FLASK_ENV') == 'testing'
    if is_testing:
        # 测试模式：不使用 Redis 消息队列，允许 TestClient 工作
        socketio.init_app(app, async_mode='eventlet')
    else:
        # 正常模式：使用 Redis 消息队列
        socketio.init_app(app, async_mode='eventlet', message_queue=app.config['REDIS_URL'])
    ma.init_app(app)

    # 4. 导入模型 (为了 Migrate)
    from models import User, Message

    # 5. 注册蓝图 (HTTP API)
    from api.auth_api import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/api')

    # 6. 注册 SocketIO 事件蓝图
    # (这一步是关键，它会加载 api/chat_events.py)，把所有的函数和socketio实例绑定
    import api.chat_events

    # 7. 注册我们的“网页”路由
    @app.route('/')
    def index():
        return render_template('index.html')

    return app

# 8. 创建“可运行”的 app 和 socketio 实例
app = create_app()

if __name__ == '__main__':
    import eventlet
    eventlet.monkey_patch()

    logging.info("正在启动 SocketIO V2.0 (Eventlet Patched) 服务器... http://127.0.0.1:5000")
    socketio.run(app, host='127.0.0.1', port=5000, debug=True)