# 智能储物柜网页控制系统

基于树莓派的储物柜借用管理系统。学生通过网页登录后申请借用，树莓派控制继电器打开柜门；借用到期前网页端发出归还提醒。

## 功能

- 学号登录 / 登出（session 会话）
- 申请借用：选择柜号、借用时长，树莓派开柜
- 归还确认：开柜并更新借用记录
- 到期提醒：前端每 30 秒轮询，临近到期或超时在页面显示警告
- 后台定时检查超时记录（每 5 分钟）
- 中英文切换

## 技术栈

- Python 3 + Flask
- SQLite（自动生成 `locker.db`）
- gpiozero 控制 GPIO 17 继电器
- 前端原生 HTML + JavaScript

## 运行方式

树莓派：

```bash
sudo apt install -y python3-flask python3-gpiozero
cd backend
python3 app.py
```

Mac（模拟模式，不会真的开柜）：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

然后在浏览器打开 `http://localhost:8000`，或 `http://树莓派IP:8000`。

## 项目结构

```
locker/
├── backend/
│   ├── app.py
│   └── requirements.txt
├── frontend/
│   ├── login.html
│   ├── index.html
│   ├── borrow.html
│   └── lang.js
├── .gitignore
└── README.md
```
