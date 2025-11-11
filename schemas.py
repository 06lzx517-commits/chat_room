from extensions import ma
from marshmallow import fields, validate

from models import Message


# 1. 注册 Schema (和电商 项目 一样)
class UserRegisterSchema(ma.Schema):
    username = fields.String(
        required=True,
        validate=validate.Length(min=4, max=80)
    )
    password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=8)
    )

# 2. 登录 Schema (和电商 项目 一样)
class UserLoginSchema(ma.Schema):
    username = fields.String(required=True)
    password = fields.String(required=True)


class MessageSchema(ma.SQLAlchemyAutoSchema):
    # "message" 是前端 v-for 循环期待的字段名
    # "content" 是 Message 模型 (models.py) 中的字段名
    message = fields.String(attribute="content")

    # "username" 是前端 v-for 期待的字段名
    # "user.username" 是通过 SQLAlchemy 关系 (models.py) 访问的
    username = fields.String(attribute="user.username")

    class Meta:
        model = Message
        load_instance = True
        # 确保包含我们定义的字段
        fields = ("username", "message", "created_at")




