"""工作流没能开始，或 agent 意外退出时，由界面运行这个文件来发送通知。

从标准输入读一行 JSON：address、title 和 message。没能发送时输出原因，原因里没有地址。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 设置查找模块和运行库的位置，要在引入 custom 之前
import main  # noqa: F401
from custom.notify import send

if __name__ == '__main__':
    asked = json.load(sys.stdin.buffer)
    why = send(asked['address'], asked['title'], asked['message'])
    sys.stdout.buffer.write(why.encode())
