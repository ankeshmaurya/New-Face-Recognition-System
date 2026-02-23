# Face Recognition Attendance System

A Flask-based web application for automated attendance tracking using facial recognition technology. The system allows you to register students, capture their faces, train a face recognition model, and automatically mark attendance for different courses and sections.

## Features

- **Student Management**: Add and manage student records with registration number, name, and roll number
- **Face Capture**: Capture multiple face images per student for training
- **Model Training**: Train LBPH face recognition model with captured faces
- **Course & Section Management**: Create courses with sections, instructors, and scheduled times
- **Automated Attendance**: Real-time face recognition to mark attendance
- **Attendance Reports**: View and download attendance records as Excel files

## Prerequisites

- Python 3.8 or higher
- Webcam for face capture and attendance marking
- pip (Python package manager)

## Installation

1. **Clone/Download the repository**

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

   Required packages:
   - numpy
   - pandas
   - opencv-contrib-python-headless
   - openpyxl
   - xlsxwriter
   - Flask
   - Pillow

## How to Run

### Windows
```powershell
python main.py
```

### Linux/macOS
```bash
python main.py
# or
./devserver.sh
```

The application will start on **http://localhost:8081**

Open your browser and navigate to `http://localhost:8081` to access the web interface.

## Usage Workflow

1. **Add Students**: Register students with their registration number, name, and roll number
2. **Capture Faces**: Capture 30+ face images for each student using the webcam
3. **Train Model**: Train the face recognition model with captured images (minimum 5 images required)
4. **Add Courses**: Create courses with course code, name, and credits
5. **Add Sections**: Create sections with instructor and scheduled time slots
6. **Mark Attendance**: Select course and section, then use webcam for automated attendance

## Time Restrictions

### Section Time Slots
Each course section has defined time slots:
- **TimeStart**: Class start time (HH:MM format, e.g., `09:00`)
- **TimeEnd**: Class end time (HH:MM format, e.g., `10:30`)

When creating a section, you must specify:
- Course Code
- Section Name
- Instructor Name
- Start Time
- End Time

### Attendance Constraints
- Attendance can only be marked once per student per course section per day
- Duplicate attendance attempts for the same session are automatically prevented
- Attendance records include the exact timestamp when marked

## Project Structure

```
├── main.py                 # Flask application
├── requirements.txt        # Python dependencies
├── haarcascade_frontalface_default.xml  # Face detection model
├── students.csv            # Student records
├── courses.csv             # Course records
├── sections.csv            # Section records with time slots
├── static/
│   ├── index.html          # Web interface
│   ├── script.js           # Frontend JavaScript
│   └── style.css           # Styles
├── dataset/                # Student face images (organized by RegNo)
├── model/
│   └── trainer.yml         # Trained face recognition model
└── attendance/
    └── attendance.csv      # Attendance records
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Web interface |
| `/api/add_student` | POST | Add new student |
| `/api/capture_faces/<reg_no>` | GET | Stream face capture |
| `/api/train` | POST | Train recognition model |
| `/api/courses` | GET/POST | Manage courses |
| `/api/sections` | GET/POST | Manage sections |
| `/api/mark_attendance` | GET | Stream attendance marking |
| `/api/attendance` | GET | View attendance records |
| `/api/attendance/summary` | GET | Get attendance summary |
| `/download_attendance` | GET | Download Excel report |

## Configuration

- **Server Port**: 8081 (configured in `main.py`)
- **Face Detection**: Haar Cascade classifier
- **Recognition Model**: LBPH (Local Binary Patterns Histograms)
- **Recognition Confidence Threshold**: 90 (lower = stricter matching)

## Troubleshooting

- **"Train model first"**: Capture faces and train the model before marking attendance
- **"Insufficient training data"**: Need at least 5 face images total
- **Camera not working**: Ensure webcam permissions are granted
- **Port already in use**: Change port in `main.py` or stop the conflicting process