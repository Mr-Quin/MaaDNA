"""读程序自带的图片。"""

import cv2
import numpy as np


def read(path, flags=cv2.IMREAD_COLOR):
    """cv2.imread 在 Windows 上打不开带中文的路径，所以自己读字节。"""
    return cv2.imdecode(np.fromfile(path, np.uint8), flags)
