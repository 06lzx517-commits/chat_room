from flask import Blueprint, request, jsonify
from models import  User
from extensions import db, jwt
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import create_access_token
from schemas import UserRegisterSchema, UserLoginSchema
from marshmallow import ValidationError

auth_bp = Blueprint('auth_api', __name__)
user_register_schema = UserRegisterSchema()
user_login_schema = UserLoginSchema()

@auth_bp.route('/auth/register', methods=['POST'])
def register():
    data_json = request.json

    try:
        data = user_register_schema.load(data_json)
    except ValidationError as err:
        return jsonify(err.messages), 400

    username = data['username']
    password = data['password']

    if db.session.query(User).filter_by(username=username).first():
        return jsonify({"error": "该用户名已被注册"}), 400

    hashed_pw = generate_password_hash(password, method='pbkdf2:sha256')
    new_user = User(username=username, password_hash=hashed_pw)
    try:
        db.session.add(new_user)
        db.session.commit()
        return jsonify({"message": f"用户 {username} 注册成功！"}), 201
    except Exception as e:
        db.session.rollback()
        print(f"error:{e}")
        return jsonify({"error": "注册失败，服务器内部错误"}), 500

@auth_bp.route('/auth/login', methods=['POST'])
def login():
    data_json = request.json
    try :
        data = user_login_schema.load(data_json)
    except ValidationError as err:
        return jsonify(err.messages), 400

    username = data['username']
    password = data['password']

    user = db.session.query(User).filter_by(username=username).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "用户名或密码错误"}), 401

    # 身份只存 ID 字符串
    identity_string = str(user.id)
    access_token = create_access_token(identity=identity_string)

    return jsonify({ "username": username, "access_token": access_token }), 200