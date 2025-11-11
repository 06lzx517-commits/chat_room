from extensions import db
from datetime import datetime, timezone

# 1. 用户表
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # 关系：“一个用户” 可以发送“多条消息”
    messages = db.relationship('Message', back_populates='user', lazy=True)

# 2. 消息表
class Message(db.Model):
    __tablename__ = 'messages'
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False) # 消息内容，包含username,message本身等等内容
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    room_name = db.Column(db.String(100), nullable=False, default='lobby', index=True)
    # 外键：“谁” 发的
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    # 关系：反向连接
    user = db.relationship('User', back_populates='messages')



