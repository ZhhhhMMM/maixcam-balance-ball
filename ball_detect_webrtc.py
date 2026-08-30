"""
MaixCAM2 钢球检测 + WebRTC 推流
-------------------------------
思路: 钢球在相机视野中是一个圆。对每帧图像依次做
  灰度 -> 高斯模糊 -> Canny 边缘 -> 找轮廓 -> 圆度判定 -> 椭圆拟合求圆心，
得到钢球圆心像素坐标 (center[0], center[1])，供后续摆杆控制定位钢球使用。
"""
from maix import time, webrtc, camera, image, display,err
import platform
import cv2
import numpy as np

# 形态学核(当前未启用膨胀/腐蚀，保留备用)
kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5,5))

def find_circle(img):
    img_cv = image.image2cv(img, False, False) 

    # 转灰度
    gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY) 

    # 高斯模糊去噪声
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)

    # 边缘检测，阈值 0，150
    edged = cv2.Canny(blurred, 50, 150)

    # 膨胀处理
    #dilated = cv2.dilate(edged, kernel, iterations=1)

    # 腐蚀处理
    #ceroded = cv2.erode(dilated, kernel, iterations=1)

    # img_show = image.cv2image(ceroded, copy=False) 
    # disp.show(img_show)

    # 找轮廓
    contours, _ = cv2.findContours(edged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # 圆度阈值
    min_circularity = 0.85

    for cnt in contours:
        # 分别计算轮廓面积和周长
        area = cv2.contourArea(cnt)
        perimeter = cv2.arcLength(cnt, True)

        # 过滤掉小轮廓
        if perimeter < 100 or area < 100:
            continue
        
        # 计算圆度(该指标是度量区域形状接近圆形的指标，值越接近1，形状越接近圆形)
        circularity = 4 * np.pi * area / (perimeter**2)
        if circularity > min_circularity:
            # 最优椭圆拟合(内部采用最小二乘法进行拟合计算)
            center, axes, angle = cv2.fitEllipse(cnt)

            # 画椭圆并标识圆心
            cv2.ellipse(img_cv, (center, axes, angle), (0, 255, 0), 1)
            # 关键输出: center 即钢球圆心像素坐标，后续控制据此定位摆杆上的钢球
            img.draw_cross(int(center[0]), int(center[1]), image.COLOR_BLUE)

    # 显示
    img_show = image.cv2image(img_cv, False, False) 
    # return img_show

def main():

    # 开启 webrtc 推流 + 板载显示（cam2 为显示通道，与推流通道共享画面）
    disp = display.Display()
    cam = camera.Camera(320, 240, image.Format.FMT_YVU420SP)
    cam2 = cam.add_channel(disp.width(), disp.height())

    server = webrtc.WebRTC()
    server.bind_camera(cam)
    server.start()

    while True:
        img = cam2.read()
        find_circle(img)

        img.draw_string(10, 40, 'fps: '+ f'{time.fps():.2f}' , image.Color.from_rgb(0, 0, 255), scale = 2)
        disp.show(img)

if __name__ == "__main__":
    main()

