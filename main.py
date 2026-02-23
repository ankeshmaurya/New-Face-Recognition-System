import cv2
import os
import pandas as pd
from flask import Flask, request, Response, jsonify, send_from_directory, send_file
from datetime import datetime
import io
import numpy as np
import logging
from functools import lru_cache
import threading

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ===============================
# APP SETUP
# ===============================
app = Flask(__name__, static_url_path='', static_folder='static')
app.secret_key = 'secret'

# ===============================
# PATHS
# ===============================
DATASET_DIR = 'dataset'
MODEL_DIR = 'model'
ATT_DIR = 'attendance'

STUDENT_FILE = 'students.csv'
ATT_FILE = os.path.join(ATT_DIR, 'attendance.csv')
COURSES_FILE = 'courses.csv'
SECTIONS_FILE = 'sections.csv'
MODEL_FILE = os.path.join(MODEL_DIR, 'trainer.yml')
CASCADE_FILE = 'haarcascade_frontalface_default.xml'

os.makedirs(DATASET_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(ATT_DIR, exist_ok=True)

# ===============================
# CSV HELPERS
# ===============================
STUDENT_COLS = ['FaceID', 'RegNo', 'Name', 'RollNo']
COURSE_COLS = ['CourseCode', 'CourseName', 'Credit']
SECTION_COLS = ['SectionID', 'CourseCode', 'Section', 'Instructor', 'TimeStart', 'TimeEnd']
ATT_COLS = ['RegNo', 'Name', 'CourseCode', 'Section', 'Date', 'Time', 'Status']

# File-level cache for student data
_student_cache = None
_student_cache_time = 0
CACHE_DURATION = 5  # seconds

def safe_csv(path, cols):
    """Read or create CSV file safely with error handling"""
    try:
        if not os.path.exists(path):
            df = pd.DataFrame(columns=cols)
            df.to_csv(path, index=False)
            logger.info(f"Created new CSV: {path}")
            return df
        
        df = pd.read_csv(path)
        # Validate columns exist
        if not all(col in df.columns for col in cols):
            logger.warning(f"CSV {path} missing columns, recreating...")
            df = pd.DataFrame(columns=cols)
            df.to_csv(path, index=False)
        return df
    except Exception as e:
        logger.error(f"Error reading CSV {path}: {e}")
        df = pd.DataFrame(columns=cols)
        df.to_csv(path, index=False)
        return df

def get_students_cached():
    """Get students with caching to improve performance"""
    global _student_cache, _student_cache_time
    current_time = datetime.now().timestamp()
    
    if _student_cache is not None and (current_time - _student_cache_time) < CACHE_DURATION:
        return _student_cache
    
    _student_cache = safe_csv(STUDENT_FILE, STUDENT_COLS)
    _student_cache_time = current_time
    return _student_cache

def write_attendance(row):
    """Write attendance record safely"""
    try:
        df = safe_csv(ATT_FILE, ATT_COLS)
        df = pd.concat([df, row], ignore_index=True)
        df.to_csv(ATT_FILE, index=False)
        logger.info(f"Attendance recorded for {row.iloc[0]['RegNo']}")
    except Exception as e:
        logger.error(f"Error writing attendance: {e}")

# Initialize files
safe_csv(STUDENT_FILE, STUDENT_COLS)
safe_csv(COURSES_FILE, COURSE_COLS)
safe_csv(SECTIONS_FILE, SECTION_COLS)
safe_csv(ATT_FILE, ATT_COLS)

# ===============================
# UTIL
# ===============================
def placeholder(text):
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.putText(img, text, (40, 240),
                cv2.FONT_HERSHEY_SIMPLEX, 1,
                (255,255,255), 2)
    return img

# ===============================
# ROUTES
# ===============================
@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')

# -------------------------------
# ADD STUDENT
# -------------------------------
@app.route('/api/add_student', methods=['POST'])
def add_student():
    try:
        data = request.get_json()
        reg = str(data.get('reg-number', '')).strip()
        name = data.get('student-name', '').strip()
        roll = data.get('roll-number', '').strip()

        # Validate input
        if not all([reg, name, roll]):
            return jsonify({'error': 'All fields are required'}), 400
        
        if len(name) < 2:
            return jsonify({'error': 'Name must be at least 2 characters'}), 400

        df = safe_csv(STUDENT_FILE, STUDENT_COLS)

        # Check for duplicate
        if reg in df['RegNo'].astype(str).values:
            return jsonify({'error': f'Student with registration {reg} already exists'}), 409

        # Get next FaceID
        face_id = 1 if df.empty else int(df['FaceID'].max()) + 1

        # Add student
        new_student = pd.DataFrame([{
            'FaceID': face_id,
            'RegNo': reg,
            'Name': name,
            'RollNo': roll
        }])
        
        df = pd.concat([df, new_student], ignore_index=True)
        df.to_csv(STUDENT_FILE, index=False)
        
        # Create folder for images
        dataset_path = os.path.join(DATASET_DIR, str(reg))
        os.makedirs(dataset_path, exist_ok=True)
        
        # Clear cache
        global _student_cache
        _student_cache = None
        
        logger.info(f"Student added: {reg} - {name}")
        return jsonify({
            'message': 'Student added successfully',
            'face_id': face_id,
            'reg_no': reg
        }), 201
    except Exception as e:
        logger.error(f"Error in add_student: {e}")
        return jsonify({'error': f'Server error: {str(e)}'}), 500

# -------------------------------
# CAPTURE FACES
# -------------------------------
@app.route('/api/capture_faces/<reg_no>')
def capture_faces(reg_no):
    try:
        students = get_students_cached()
        row = students[students['RegNo'].astype(str) == str(reg_no)]

        if row.empty:
            return jsonify({'error': 'Student not found'}), 404

        face_id = int(row.iloc[0]['FaceID'])
        student_name = row.iloc[0]['Name']
        
        return Response(face_stream(face_id, str(reg_no), student_name),
                        mimetype='multipart/x-mixed-replace; boundary=frame')
    except Exception as e:
        logger.error(f"Error in capture_faces: {e}")
        return jsonify({'error': f'Capture failed: {str(e)}'}), 500

def face_stream(face_id, reg_no, student_name):
    """Stream video and capture face images with optimized performance"""
    cap = None
    detector = None
    saved = 0
    failed_frames = 0
    total_frames = 0
    
    try:
        cap = cv2.VideoCapture(0)
        
        # Set camera properties for better performance
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 480)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)
        cap.set(cv2.CAP_PROP_FPS, 30)
        
        detector = cv2.CascadeClassifier(CASCADE_FILE)
        
        # Use registration number as folder name
        folder = os.path.join(DATASET_DIR, str(reg_no))
        os.makedirs(folder, exist_ok=True)
        
        logger.info(f"Starting face capture for {reg_no} ({student_name})")

        while saved < 30:
            ret, frame = cap.read()
            if not ret:
                failed_frames += 1
                if failed_frames > 10:
                    logger.error("Camera read errors exceed threshold")
                    break
                continue
            
            total_frames += 1
            failed_frames = 0
            
            # Optimize for face detection
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, 1.1, 4, minSize=(50, 50))

            if len(faces) > 0:
                (x, y, w, h) = faces[0]  # Get largest face
                face_roi = gray[y:y+h, x:x+w]
                
                # Ensure face is large enough for training
                if w > 40 and h > 40:
                    try:
                        cv2.imwrite(f"{folder}/{saved}.jpg", face_roi)
                        saved += 1
                    except Exception as e:
                        logger.error(f"Failed to save image {saved}: {e}")
                
                cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
            
            # Display status
            status_text = f'Capturing {saved}/30 for {student_name}'
            cv2.putText(frame, status_text, (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            # Add helpful instruction
            if saved < 10:
                cv2.putText(frame, 'Move your face around for better coverage', (10, 60),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)

            # Encode and yield frame
            _, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
                   buf.tobytes() + b'\r\n')

        # All faces captured successfully
        logger.info(f"Face capture completed for {reg_no}: {saved} images saved")
        
        # Send final success message by streaming a placeholder
        success_msg = f"SUCCESS: {saved} images captured for {student_name}"
        img = np.zeros((480, 360, 3), dtype=np.uint8)
        cv2.putText(img, success_msg, (50, 180),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.putText(img, "Ready to train!", (120, 220),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        _, buf = cv2.imencode('.jpg', img)
        yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
               buf.tobytes() + b'\r\n')

    except Exception as e:
        logger.error(f"Error in face_stream: {e}")
    finally:
        if cap:
            cap.release()

# -------------------------------
# UPLOAD FACES
# -------------------------------
@app.route('/api/upload_faces/<reg_no>', methods=['POST'])
def upload_faces(reg_no):
    """Handle image upload for student face registration"""
    try:
        students = get_students_cached()
        row = students[students['RegNo'].astype(str) == str(reg_no)]

        if row.empty:
            return jsonify({'error': 'Student not found'}), 404

        dataset_path = os.path.join(DATASET_DIR, str(reg_no))
        os.makedirs(dataset_path, exist_ok=True)

        uploaded_count = 0
        
        # Check if files were provided
        if 'files' not in request.files:
            return jsonify({'error': 'No files provided'}), 400

        files = request.files.getlist('files')
        
        for idx, file in enumerate(files):
            if file and file.filename:
                try:
                    # Save image with sequential numbering
                    filename = f"{uploaded_count}.jpg"
                    filepath = os.path.join(dataset_path, filename)
                    
                    # Open image and validate
                    from PIL import Image
                    img = Image.open(file.stream)
                    
                    # Convert to grayscale and save
                    img_gray = img.convert('L')
                    img_gray.save(filepath, 'JPEG', quality=85)
                    
                    uploaded_count += 1
                    logger.info(f"Saved face image {uploaded_count} for {reg_no}")
                    
                except Exception as e:
                    logger.error(f"Failed to process image {file.filename}: {e}")
                    continue

        if uploaded_count == 0:
            return jsonify({'error': 'No valid images could be uploaded'}), 400

        logger.info(f"Upload completed for {reg_no}: {uploaded_count} images saved")
        
        # Clear cache to refresh student data
        global _student_cache
        _student_cache = None
        
        return jsonify({
            'message': f'Successfully uploaded {uploaded_count} face images',
            'uploaded': uploaded_count,
            'reg_no': reg_no
        }), 200

    except Exception as e:
        logger.error(f"Error in upload_faces: {e}")
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500

# -------------------------------
# TRAIN MODEL
# -------------------------------
@app.route('/api/train', methods=['POST'])
def train():
    """Train face recognition model with student count and progress info"""
    try:
        logger.info("Training started...")
        students = safe_csv(STUDENT_FILE, STUDENT_COLS)
        
        faces, labels = [], []
        student_count = 0
        total_images = 0

        # Iterate through dataset folders
        dataset_folders = [f for f in os.listdir(DATASET_DIR) 
                          if os.path.isdir(os.path.join(DATASET_DIR, f))]
        
        logger.info(f"Found {len(dataset_folders)} folders in dataset")

        for reg_no in dataset_folders:
            path = os.path.join(DATASET_DIR, reg_no)
            
            try:
                # Get FaceID from student registration number
                student = students[students['RegNo'].astype(str) == str(reg_no)]
                if student.empty:
                    logger.warning(f"No student found for {reg_no}, skipping")
                    continue
                
                face_id = int(student.iloc[0]['FaceID'])
                student_count += 1
                
                # Load images from folder
                img_files = [f for f in os.listdir(path) 
                            if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
                
                if not img_files:
                    logger.warning(f"No images found for student {reg_no}")
                    continue
                
                for img_file in img_files:
                    try:
                        img_path = os.path.join(path, img_file)
                        img_data = cv2.imread(img_path, 0)
                        
                        # Validate image
                        if img_data is None or img_data.size == 0:
                            logger.warning(f"Skipping corrupted image: {img_file}")
                            continue
                        
                        faces.append(img_data)
                        labels.append(face_id)
                        total_images += 1
                    except Exception as e:
                        logger.error(f"Error loading image {img_file}: {e}")
                        continue
            
            except Exception as e:
                logger.error(f"Error processing folder {reg_no}: {e}")
                continue

        # Validate training data
        if not faces or not labels:
            logger.error("No training data available")
            return jsonify({
                'error': 'No training data available. Please add students and capture faces.',
                'students': student_count,
                'images': total_images
            }), 400
        
        if len(faces) < 5:
            logger.error(f"Insufficient training data: {len(faces)} images")
            return jsonify({
                'error': 'Insufficient training data. Need at least 5 face images.',
                'students': student_count,
                'images': total_images
            }), 400

        # Train model
        logger.info(f"Training model with {student_count} students and {total_images} images")
        
        model = cv2.face.LBPHFaceRecognizer_create()
        model.train(faces, np.array(labels))
        
        # Ensure model directory exists
        os.makedirs(MODEL_DIR, exist_ok=True)
        model.write(MODEL_FILE)
        
        logger.info(f"Model training completed successfully")
        
        return jsonify({
            'message': 'Model trained successfully',
            'students': student_count,
            'images': total_images,
            'timestamp': datetime.now().isoformat()
        }), 200
    
    except Exception as e:
        logger.error(f"Error in train: {e}")
        return jsonify({'error': f'Training failed: {str(e)}'}), 500

# ===============================
# COURSES & SECTIONS MANAGEMENT
# ===============================
@app.route('/api/courses', methods=['GET', 'POST'])
def manage_courses():
    """Get all courses or add a new course"""
    try:
        if request.method == 'GET':
            courses = safe_csv(COURSES_FILE, COURSE_COLS)
            return jsonify(courses.to_dict('records')), 200
        
        else:  # POST - Add new course
            data = request.get_json()
            code = str(data.get('course_code', '')).strip().upper()
            name = data.get('course_name', '').strip()
            credit = int(data.get('credit', 0))
            
            if not all([code, name, credit]) or credit <= 0:
                return jsonify({'error': 'Valid course code, name, and credit required'}), 400
            
            courses = safe_csv(COURSES_FILE, COURSE_COLS)
            if code in courses['CourseCode'].values:
                return jsonify({'error': 'Course code already exists'}), 409
            
            new_course = pd.DataFrame([{
                'CourseCode': code,
                'CourseName': name,
                'Credit': credit
            }])
            
            courses = pd.concat([courses, new_course], ignore_index=True)
            courses.to_csv(COURSES_FILE, index=False)
            logger.info(f"Course added: {code}")
            
            return jsonify({'message': 'Course added successfully', 'course_code': code}), 201
    
    except Exception as e:
        logger.error(f"Error in manage_courses: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/sections', methods=['GET', 'POST'])
def manage_sections():
    """Get sections or add a new section"""
    try:
        if request.method == 'GET':
            sections = safe_csv(SECTIONS_FILE, SECTION_COLS)
            return jsonify(sections.to_dict('records')), 200
        
        else:  # POST - Add new section
            data = request.get_json()
            code = str(data.get('course_code', '')).strip().upper()
            section = str(data.get('section', '')).strip().upper()
            instructor = data.get('instructor', '').strip()
            time_start = data.get('time_start', '').strip()  # HH:MM format
            time_end = data.get('time_end', '').strip()
            
            if not all([code, section, instructor, time_start, time_end]):
                return jsonify({'error': 'All fields required'}), 400
            
            # Validate course exists
            courses = safe_csv(COURSES_FILE, COURSE_COLS)
            if code not in courses['CourseCode'].values:
                return jsonify({'error': 'Course code does not exist'}), 404
            
            sections = safe_csv(SECTIONS_FILE, SECTION_COLS)
            
            # Check for duplicate section
            existing = sections[(sections['CourseCode'] == code) & 
                              (sections['Section'] == section)]
            if not existing.empty:
                return jsonify({'error': 'Section already exists for this course'}), 409
            
            section_id = f"{code}-{section}"
            
            new_section = pd.DataFrame([{
                'SectionID': section_id,
                'CourseCode': code,
                'Section': section,
                'Instructor': instructor,
                'TimeStart': time_start,
                'TimeEnd': time_end
            }])
            
            sections = pd.concat([sections, new_section], ignore_index=True)
            sections.to_csv(SECTIONS_FILE, index=False)
            logger.info(f"Section added: {section_id}")
            
            return jsonify({'message': 'Section added successfully', 'section_id': section_id}), 201
    
    except Exception as e:
        logger.error(f"Error in manage_sections: {e}")
        return jsonify({'error': str(e)}), 500

# -------------------------------
# MARK ATTENDANCE
# -------------------------------
@app.route('/api/mark_attendance')
def mark_attendance():
    course_code = request.args.get('course_code', '').upper()
    section = request.args.get('section', '').upper()
    
    if not course_code or not section:
        img = placeholder("Select Course & Section")
        _, b = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return Response(b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + b.tobytes() + b'\r\n',
                        mimetype='multipart/x-mixed-replace; boundary=frame')
    
    return Response(attendance_stream(course_code, section),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

def attendance_stream(course_code, section):
    """Stream attendance marking with optimized face detection"""
    cap = None
    detector = None
    model = None
    
    try:
        if not os.path.exists(MODEL_FILE):
            img = placeholder("Train model first")
            _, b = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + b.tobytes() + b'\r\n'
            return

        students = get_students_cached().set_index('FaceID')
        
        model = cv2.face.LBPHFaceRecognizer_create()
        model.read(MODEL_FILE)

        cap = cv2.VideoCapture(0)
        
        # Optimize camera settings
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 480)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)
        cap.set(cv2.CAP_PROP_FPS, 30)
        
        detector = cv2.CascadeClassifier(CASCADE_FILE)
        
        # Track marked attendance to avoid duplicates for this specific class session
        marked_today = {}
        today = datetime.now().strftime('%Y-%m-%d')
        att_df = safe_csv(ATT_FILE, ATT_COLS)
        
        # Filter for specific course/section/date
        session_marked = att_df[(att_df['Date'] == today) & 
                               (att_df['CourseCode'] == course_code) & 
                               (att_df['Section'] == section)]
        marked_today = set(session_marked['RegNo'].values) if not session_marked.empty else set()

        frame_count = 0
        
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_count += 1
            
            # Process every frame for smooth operation
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, 1.1, 4, minSize=(50, 50))

            for (x, y, w, h) in faces:
                try:
                    face_roi = gray[y:y+h, x:x+w]
                    fid, conf = model.predict(face_roi)
                    
                    msg, col = "Unknown", (0, 0, 255)

                    # Confidence threshold for recognition
                    if conf < 90 and fid in students.index:
                        s = students.loc[fid]
                        reg_no = s['RegNo']
                        
                        # Check if not already marked for this session
                        if reg_no not in marked_today:
                            try:
                                write_attendance(pd.DataFrame([{
                                    'RegNo': reg_no,
                                    'Name': s['Name'],
                                    'CourseCode': course_code,
                                    'Section': section,
                                    'Date': today,
                                    'Time': datetime.now().strftime('%H:%M:%S'),
                                    'Status': 'Present'
                                }]))
                                marked_today.add(reg_no)
                                msg = f"✓ {s['Name']}"
                                col = (0, 255, 0)
                                logger.info(f"Attendance marked: {reg_no} for {course_code}-{section}")
                            except Exception as e:
                                logger.error(f"Failed to mark attendance: {e}")
                                msg = "Error saving"
                                col = (0, 165, 255)
                        else:
                            msg = f"✓ Already marked"
                            col = (0, 255, 255)
                    
                except Exception as e:
                    logger.error(f"Face recognition error: {e}")
                    msg = "Error"
                    col = (0, 0, 255)

                # Draw rectangle and label
                cv2.rectangle(frame, (x, y), (x+w, y+h), col, 2)
                cv2.putText(frame, msg, (x, y-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, col, 2)
            
            # Display session info
            session_text = f"{course_code} - Section {section} | Marked: {len(marked_today)}"
            cv2.putText(frame, session_text, (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)

            # Encode and yield frame
            _, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n'
    
    except Exception as e:
        logger.error(f"Error in attendance_stream: {e}")
    finally:
        if cap:
            cap.release()

# -------------------------------
# VIEW ATTENDANCE
# -------------------------------
@app.route('/api/attendance')
def view_attendance():
    """Get attendance records with filtering by course and section"""
    try:
        df = safe_csv(ATT_FILE, ATT_COLS)
        
        # Get optional filters from query parameters
        course_code = request.args.get('course_code', '').upper()
        section = request.args.get('section', '').upper()
        
        if not df.empty:
            # Apply course filter if provided
            if course_code:
                df = df[df['CourseCode'] == course_code]
            
            # Apply section filter if provided
            if section:
                df = df[df['Section'] == section]
            
            df['Date'] = pd.to_datetime(df['Date'])
            df = df.sort_values(['Date', 'Time'], ascending=False)
        
        return jsonify(df.to_dict('records'))
    except Exception as e:
        logger.error(f"Error in view_attendance: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/attendance/summary')
def attendance_summary():
    """Get attendance summary by course and section"""
    try:
        courses = safe_csv(COURSES_FILE, COURSE_COLS)
        sections = safe_csv(SECTIONS_FILE, SECTION_COLS)
        att_df = safe_csv(ATT_FILE, ATT_COLS)
        
        summary = []
        
        for _, section in sections.iterrows():
            section_id = section['SectionID']
            course_code = section['CourseCode']
            sec = section['Section']
            
            # Count attendance for this section
            session_att = att_df[(att_df['CourseCode'] == course_code) & 
                                (att_df['Section'] == sec)]
            
            unique_students = session_att['RegNo'].nunique() if not session_att.empty else 0
            total_records = len(session_att)
            
            summary.append({
                'section_id': section_id,
                'course_code': course_code,
                'section': sec,
                'instructor': section['Instructor'],
                'time_start': section['TimeStart'],
                'time_end': section['TimeEnd'],
                'students_marked': unique_students,
                'total_records': total_records
            })
        
        return jsonify(summary), 200
    except Exception as e:
        logger.error(f"Error in attendance_summary: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/attendance/course/<course_code>/section/<section>')
def attendance_by_course_section(course_code, section):
    """Get detailed attendance for a specific course/section including absent students"""
    try:
        students = safe_csv(STUDENT_FILE, STUDENT_COLS)
        att_df = safe_csv(ATT_FILE, ATT_COLS)
        
        course_code = course_code.upper()
        section = section.upper()
        
        # Get attendance records for this course/section
        session_att = att_df[(att_df['CourseCode'] == course_code) & 
                            (att_df['Section'] == section)]
        
        # Build attendance records with status
        attendance_records = []
        
        for _, student in students.iterrows():
            reg_no = student['RegNo']
            
            # Check if student has attendance record for this session
            student_att = session_att[session_att['RegNo'] == reg_no]
            
            if not student_att.empty:
                # Student marked attendance
                record = student_att.iloc[0].to_dict()
                record['Status'] = 'Present'
                attendance_records.append(record)
            else:
                # Student absent
                attendance_records.append({
                    'RegNo': reg_no,
                    'Name': student['Name'],
                    'CourseCode': course_code,
                    'Section': section,
                    'Date': datetime.now().strftime('%Y-%m-%d'),
                    'Time': '-',
                    'Status': 'Absent'
                })
        
        return jsonify(attendance_records), 200
    except Exception as e:
        logger.error(f"Error in attendance_by_course_section: {e}")
        return jsonify({'error': str(e)}), 500

# -------------------------------
# DOWNLOAD
# -------------------------------
@app.route('/download_attendance')
def download_attendance():
    """Download attendance as Excel with course/section info and absent students marked"""
    try:
        output = io.BytesIO()
        att_df = safe_csv(ATT_FILE, ATT_COLS)
        students = safe_csv(STUDENT_FILE, STUDENT_COLS)
        
        if att_df.empty:
            return jsonify({'error': 'No attendance records to download'}), 404
        
        # Get optional filters
        course_code = request.args.get('course_code', '').upper()
        section = request.args.get('section', '').upper()
        
        # Apply filters if provided
        if course_code:
            att_df = att_df[att_df['CourseCode'] == course_code]
        if section:
            att_df = att_df[att_df['Section'] == section]
        
        # Build complete attendance with absent students
        if course_code and section:
            # Get all unique students
            unique_students = students['RegNo'].unique()
            complete_records = []
            
            for reg_no in unique_students:
                student = students[students['RegNo'] == reg_no].iloc[0]
                
                # Check if student has attendance record
                student_att = att_df[(att_df['RegNo'] == reg_no) & 
                                    (att_df['CourseCode'] == course_code) & 
                                    (att_df['Section'] == section)]
                
                if not student_att.empty:
                    record = student_att.iloc[0].to_dict()
                    record['Status'] = 'Present'
                else:
                    record = {
                        'RegNo': reg_no,
                        'Name': student['Name'],
                        'CourseCode': course_code,
                        'Section': section,
                        'Date': datetime.now().strftime('%Y-%m-%d'),
                        'Time': '-',
                        'Status': 'Absent'
                    }
                complete_records.append(record)
            
            df = pd.DataFrame(complete_records)
        else:
            df = att_df.copy()
            df['Status'] = 'Present'
        
        # Format dataframe for export
        df['Date'] = pd.to_datetime(df['Date']).dt.strftime('%Y-%m-%d')
        
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            # Write main data
            df.to_excel(writer, index=False, sheet_name='Attendance')
            
            # Add summary sheet
            if 'Status' in df.columns:
                summary = df.groupby(['RegNo', 'Status']).size().unstack(fill_value=0)
                summary['Name'] = summary.index.map(
                    dict(zip(students['RegNo'], students['Name']))
                )
                summary = summary.reset_index()
                summary_cols = ['RegNo', 'Name', 'Present', 'Absent'] if 'Absent' in summary.columns else ['RegNo', 'Name', 'Present']
                summary = summary[summary_cols] if all(col in summary.columns for col in summary_cols) else summary
            else:
                summary = df.groupby('RegNo').size().reset_index(name='Total Classes')
                summary['Name'] = summary['RegNo'].map(
                    dict(zip(students['RegNo'], students['Name']))
                )
                summary = summary[['RegNo', 'Name', 'Total Classes']]
            
            summary.to_excel(writer, index=False, sheet_name='Summary')
            
            # Format workbook
            workbook = writer.book
            worksheet = writer.sheets['Attendance']
            header_format = workbook.add_format({'bold': True, 'bg_color': '#4472C4', 'font_color': 'white'})
            present_format = workbook.add_format({'bg_color': '#90EE90'})
            absent_format = workbook.add_format({'bg_color': '#FFB6C6'})
            
            # Write headers
            for col_num, value in enumerate(df.columns.values):
                worksheet.write(0, col_num, value, header_format)
            
            # Format rows based on status
            for row_num, row in enumerate(df.values, start=1):
                for col_num, value in enumerate(row):
                    if 'Status' in df.columns and df.columns[col_num] == 'Status':
                        if value == 'Present':
                            worksheet.write(row_num, col_num, value, present_format)
                        elif value == 'Absent':
                            worksheet.write(row_num, col_num, value, absent_format)
                        else:
                            worksheet.write(row_num, col_num, value)
        
        output.seek(0)
        logger.info(f"Attendance exported to Excel - Course: {course_code}, Section: {section}")
        
        filename = f'attendance'
        if course_code:
            filename += f'_{course_code}'
        if section:
            filename += f'_{section}'
        filename += f'_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"Error downloading attendance: {e}")
        return jsonify({'error': f'Download failed: {str(e)}'}), 500

# ===============================
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8081, debug=False)
