# 1. 基础镜像：使用一个精简的 Python 3.11 镜像
FROM python:3.11-slim

# 2. 设置工作目录：告诉 Docker 之后的所有命令都在 /app 目录里执行
WORKDIR /app

# 3. 复制依赖文件
#    我们只先复制 requirements.txt，这样 Docker 就可以缓存已安装的包
COPY requirements.txt .

# 4. 安装依赖
#    --no-cache-dir 不保留缓存，让镜像更小
#    --default-timeout=100 增加超时（国内网络有时需要）
RUN pip install --no-cache-dir --default-timeout=100 -r requirements.txt

# 5. 复制你的所有项目代码到 /app 目录
COPY . .

# 6. 【关键】暴露 Gunicorn 运行的端口
EXPOSE 5000

# 7. 启动命令：
#    使用 Gunicorn 启动，-k eventlet (使用协程)，-w 4 (4个进程)
#    -b 0.0.0.0:5000 (监听所有 IP，这是 Docker 必需的)
CMD ["gunicorn", "-k", "eventlet", "-w", "4", "-b", "0.0.0.0:5000", "app:app"]