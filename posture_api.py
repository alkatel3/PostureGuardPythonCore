from flask import Flask, request, jsonify
from flask_cors import CORS
import cv2
import mediapipe as mp
import numpy as np
import base64

from auth import token_required

app = Flask(__name__)
CORS(app)

class PostureDetector:
    def __init__(self):
        self.mp_pose = mp.solutions.pose
        self.pose = self.mp_pose.Pose(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.mp_drawing = mp.solutions.drawing_utils
        
        self.ideal_neck_angle = 165
        self.ideal_back_angle = 170
        self.angle_tolerance = 20
        
    def calculate_angle(self, a, b, c):
        a = np.array(a)
        b = np.array(b)
        c = np.array(c)
        
        radians = np.arctan2(c[1]-b[1], c[0]-b[0]) - np.arctan2(a[1]-b[1], a[0]-b[0])
        angle = np.abs(radians * 180.0 / np.pi)
        
        if angle > 180.0:
            angle = 360 - angle
            
        return angle
    
    def analyze_posture(self, landmarks, img_width, img_height):
        # Зручний доступ до landmarkів
        mp_lm = self.mp_pose.PoseLandmark

        def xy(lm_point):
            return [
                lm_point.x * img_width,
                lm_point.y * img_height
            ]

        nose = xy(landmarks[mp_lm.NOSE.value])

        left_shoulder = xy(landmarks[mp_lm.LEFT_SHOULDER.value])
        right_shoulder = xy(landmarks[mp_lm.RIGHT_SHOULDER.value])

        left_hip = xy(landmarks[mp_lm.LEFT_HIP.value])
        right_hip = xy(landmarks[mp_lm.RIGHT_HIP.value])

        left_ear = xy(landmarks[mp_lm.LEFT_EAR.value])
        right_ear = xy(landmarks[mp_lm.RIGHT_EAR.value])

        left_wrist = xy(landmarks[mp_lm.LEFT_WRIST.value])
        right_wrist = xy(landmarks[mp_lm.RIGHT_WRIST.value])

        left_ankle = xy(landmarks[mp_lm.LEFT_ANKLE.value])
        right_ankle = xy(landmarks[mp_lm.RIGHT_ANKLE.value])

        mid_shoulder = [
            (left_shoulder[0] + right_shoulder[0]) / 2,
            (left_shoulder[1] + right_shoulder[1]) / 2
        ]

        mid_hip = [
            (left_hip[0] + right_hip[0]) / 2,
            (left_hip[1] + right_hip[1]) / 2
        ]

        mid_ankle = [
            (left_ankle[0] + right_ankle[0]) / 2,
            (left_ankle[1] + right_ankle[1]) / 2
        ]

        # Базові кути як у тебе
        neck_angle = self.calculate_angle(nose, mid_shoulder, mid_hip)
        back_angle = self.calculate_angle(
            mid_shoulder, mid_hip,
            [mid_hip[0], mid_hip[1] + 100]
        )
        
        is_correct_posture: bool = True 
        # posture_status = "CORRECT_POSTURE"
        warnings = []

        def flag(msg: str):
            # nonlocal posture_status
            nonlocal is_correct_posture
            warnings.append(msg)
            # posture_status = "BAD_POSTURE"
            is_correct_posture = False

        height = img_height
        width = img_width

        # === 1. Твої базові перевірки ===

        if neck_angle < self.ideal_neck_angle - self.angle_tolerance:
            flag("Head tilted too far forward")

        if back_angle < self.ideal_back_angle - self.angle_tolerance:
            flag("Back is too arched")

        shoulder_diff_px = abs(left_shoulder[1] - right_shoulder[1])
        # поріг як ~3% висоти кадру
        if shoulder_diff_px > 0.03 * height:
            flag("The shoulders are uneven")

        # === 2. Head tilt sideways (нахил голови вбік) ===
        ear_diff_px = abs(left_ear[1] - right_ear[1])
        if ear_diff_px > 0.025 * height:
            flag("Head tilted sideways")

        # === 3. Pelvic tilt (перекіс тазу) ===
        pelvic_tilt_px = abs(left_hip[1] - right_hip[1])
        if pelvic_tilt_px > 0.03 * height:
            flag("Pelvis is tilted")

        # === 4. Side lean (завал корпусу вбік) ===
        side_lean_px = abs(mid_shoulder[0] - mid_hip[0])
        if side_lean_px > 0.04 * width:
            flag("Body is leaning sideways")

        # === 5. Forward head posture (приблизно, по вертикалі) ===
        # дивимось, наскільки далеко ніс "виїхав" вниз відносно плечей
        neck_length_px = abs(mid_shoulder[1] - mid_hip[1])  # висота тулуба
        nose_to_shoulder_px = abs(nose[1] - mid_shoulder[1])

        head_forward_flag = False
        if neck_length_px > 0:  # щоб не ділити на нуль
            ratio = nose_to_shoulder_px / neck_length_px
            # якщо голова опустилась дуже низько відносно плечей
            if ratio > 0.6:  # емпіричне значення
                head_forward_flag = True
                flag("Head is pushed forward relative to torso")

        # === 6. Weight shift (перенесення ваги на одну ногу) ===
        weight_shift_px = abs(mid_hip[0] - mid_ankle[0])
        if weight_shift_px > 0.05 * width:
            flag("Weight is shifted to one leg")

        # === 7. Arms raised (руки вище плечей) ===
        arms_raised = False
        if left_wrist[1] < left_shoulder[1] - 0.02 * height:
            arms_raised = True
        if right_wrist[1] < right_shoulder[1] - 0.02 * height:
            arms_raised = True

        if arms_raised:
            flag("Arms are raised above shoulder level")

        # === 8. Slouching posture (сутулість) ===
        if head_forward_flag and back_angle < self.ideal_back_angle - self.angle_tolerance:
            flag("Slouching posture (head forward and curved back)")

        # Додаткові метрики (для графіків / дебагу)
        details = {
            'shoulderHeightDiffPx': round(shoulder_diff_px, 2),
            'headTiltSideDiffPx': round(ear_diff_px, 2),
            'pelvicTiltDiffPx': round(pelvic_tilt_px, 2),
            'sideLeanDiffPx': round(side_lean_px, 2),
            'neckLengthPx': round(neck_length_px, 2),
            'noseToShoulderPx': round(nose_to_shoulder_px, 2),
            'weightShiftDiffPx': round(weight_shift_px, 2),
            'armsRaised': arms_raised,
            'neckAngle': round(neck_angle, 2),
            'backAngle': round(back_angle, 2),
        }

        return {
            # 'status': posture_status,
            'isCorrectPosture': is_correct_posture,
            'warnings': warnings,
            'details': details
        }

    
    # def draw_info(self, image, analysis):
    #     color = (0, 255, 0) if analysis['status'] == 'CORRECT_POSTURE' else (0, 0, 255)
        
    #     cv2.putText(image, analysis['status'], (10, 40),
    #                cv2.FONT_HERSHEY_SIMPLEX, 1, color, 2)
        
    #     cv2.putText(image, f"Neck: {analysis['neckAngle']}", (10, 80),
    #                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    #     cv2.putText(image, f"Back: {analysis['backAngle']}", (10, 110),
    #                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        
    #     y_offset = 150
    #     for warning in analysis['warnings']:
    #         cv2.putText(image, f"! {warning}", (10, y_offset),
    #                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    #         y_offset += 30
        
    #     return image
    
    def process_base64_image(self, base64_string, draw_skeleton=True):
        try:
            if ',' in base64_string:
                base64_string = base64_string.split(',')[1]
            
            base64_string = base64_string.strip().replace('\n', '').replace('\r', '')
            
            image_bytes = base64.b64decode(base64_string)
            nparr = np.frombuffer(image_bytes, np.uint8)
            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if frame is None:
                raise ValueError("Failed to decode image")
            
            image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image.flags.writeable = False
            
            results = self.pose.process(image)
            
            image.flags.writeable = True
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
            
            analysis = None
            
            if results.pose_landmarks:
                # малюємо скелет тільки якщо draw_skeleton = True
                if draw_skeleton:
                    self.mp_drawing.draw_landmarks(
                        image,
                        results.pose_landmarks,
                        self.mp_pose.POSE_CONNECTIONS,
                        self.mp_drawing.DrawingSpec(color=(245,117,66), thickness=2, circle_radius=2),
                        self.mp_drawing.DrawingSpec(color=(245,66,230), thickness=2, circle_radius=2)
                    )
                
                h, w = image.shape[:2]
                analysis = self.analyze_posture(results.pose_landmarks.landmark, w, h)

                # image = self.draw_info(image, analysis)
            else:
                analysis = {
                    'isCorrectPosture': False,
                    'warnings': ['Pose not detected'],
                    'details': {}
                }
            
            _, buffer = cv2.imencode('.jpg', image)
            result_base64 = base64.b64encode(buffer).decode('utf-8')
            
            return {
                'success': True,
                'imageBase64': f"data:image/jpeg;base64,{result_base64}",
                'isCorrectPosture': analysis['isCorrectPosture'],
                'details': analysis.get('details', {}),                
                'warnings': analysis['warnings']
            }
            
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
                'imageBase64': None,
                'isCorrectPosture': False,
                'warnings': [str(e)]
            }


detector = PostureDetector()

@app.route('/api/posture/analyze', methods=['POST'])
@token_required 
def analyze_posture():
    try:
        data = request.get_json()
        
        image_base64 = data.get('imageBase64')
        
        if not image_base64:
            return jsonify({
                'success': False,
                'error': 'No image data provided (ImageBase64 / imageBase64)'
            }), 400
        
        show_skeleton = bool(data.get('showSkeleton', True))

        result = detector.process_base64_image(
            image_base64,
            draw_skeleton=show_skeleton
        )
        
        return jsonify(result), 200 if result['success'] else 500
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/health', methods=['GET'])
@token_required 
def health_check():
    return jsonify({'status': 'healthy'}), 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)