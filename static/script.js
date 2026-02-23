document.addEventListener('DOMContentLoaded', () => {

    /* ================================
       GLOBAL ELEMENTS
    ================================= */
    const sidebarLinks = document.querySelectorAll('.sidebar-menu a');
    const sections = document.querySelectorAll('.content-section');
    const darkModeToggle = document.querySelector('.dark-mode-toggle');

    const addStudentWebcam = document.getElementById('add-student-webcam');
    const markAttendanceWebcam = document.getElementById('mark-attendance-webcam');

    let attendanceRefreshInterval = null;

    /* ================================
       INITIALIZE DASHBOARD
    ================================= */
    // Update current date and time
    function updateDateTime() {
        const dateTimeEl = document.getElementById('current-datetime');
        if (dateTimeEl) {
            const now = new Date();
            const options = { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' };
            dateTimeEl.textContent = now.toLocaleDateString('en-US', options);
        }
    }
    updateDateTime();
    setInterval(updateDateTime, 60000);

    // Fetch and display statistics
    async function updateDashboardStats() {
        try {
            const response = await fetch('/api/attendance');
            const data = await response.json();
            
            const statsContainer = document.getElementById('stats-container');
            if (statsContainer && data.length > 0) {
                statsContainer.style.display = 'grid';

                // Calculate stats
                const today = new Date().toISOString().split('T')[0];
                const todayRecords = data.filter(item => item.Date === today);
                const totalRecords = data.length;
                const uniqueStudents = new Set(data.map(item => item.RegNo)).size;

                document.getElementById('total-students').textContent = uniqueStudents;
                document.getElementById('present-today').textContent = todayRecords.length;
                document.getElementById('faces-recorded').textContent = totalRecords;

                // Calculate average attendance
                const avgAttendance = uniqueStudents > 0 ? Math.round((totalRecords / uniqueStudents) / 5 * 100) : 0;
                document.getElementById('avg-attendance').textContent = avgAttendance + '%';
            }
        } catch (err) {
            console.error('Failed to load stats:', err);
        }
    }
    updateDashboardStats();

    /* ================================
       SPA NAVIGATION
    ================================= */
    sidebarLinks.forEach(link => {
        link.addEventListener('click', (e) => {
            e.preventDefault();

            sidebarLinks.forEach(l => l.classList.remove('active'));
            link.classList.add('active');

            const targetId = link.getAttribute('href').substring(1);

            // Stop streams
            if (targetId !== 'add-student') {
                addStudentWebcam.src = '';
                addStudentWebcam.style.display = 'none';
            }

            if (targetId !== 'mark-attendance') {
                markAttendanceWebcam.src = '';
                document.getElementById('attendance-camera-section').style.display = 'none';
            }

            sections.forEach(section => {
                section.classList.remove('active');
                if (section.id === targetId) {
                    section.classList.add('active');
                }
            });

            if (targetId === 'mark-attendance') {
                loadCoursesForAttendance();
            }

            if (targetId === 'manage-courses') {
                loadCourses();
            }

            if (targetId === 'manage-sections') {
                loadSectionsManagement();
            }

            if (targetId === 'view-attendance') {
                fetchAttendanceData();
                attendanceRefreshInterval = setInterval(fetchAttendanceData, 3000);
            } else {
                clearInterval(attendanceRefreshInterval);
            }
        });
    });


    /* ================================
       DARK MODE
    ================================= */
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (localStorage.getItem('theme') === 'dark' ||
        (!localStorage.getItem('theme') && prefersDark)) {
        document.body.classList.add('dark-mode');
    }

    darkModeToggle.addEventListener('click', () => {
        document.body.classList.toggle('dark-mode');
        localStorage.setItem(
            'theme',
            document.body.classList.contains('dark-mode') ? 'dark' : 'light'
        );
    });

    feather.replace();


    /* ================================
       ADD STUDENT SECTION
    ================================= */
    const addStudentForm = document.getElementById('add-student-form');
    let currentStudent = null;

    // Show modal to choose between camera and upload
    function showCaptureMethodModal(regNo, studentName) {
        const modal = document.createElement('div');
        modal.className = 'modal-overlay';
        modal.innerHTML = `
            <div class="modal-content capture-modal">
                <h2>Choose Capture Method</h2>
                <p>Select how you want to add face images for ${studentName}</p>
                <div class="modal-buttons">
                    <button class="btn btn-primary btn-modal" id="choose-camera">
                        <i data-feather="camera"></i>
                        <span>Use Camera</span>
                    </button>
                    <button class="btn btn-secondary btn-modal" id="choose-upload">
                        <i data-feather="upload"></i>
                        <span>Upload Images</span>
                    </button>
                </div>
            </div>
        `;
        document.body.appendChild(modal);
        feather.replace();

        document.getElementById('choose-camera').addEventListener('click', () => {
            modal.remove();
            startCameraCapture(regNo, studentName);
        });

        document.getElementById('choose-upload').addEventListener('click', () => {
            modal.remove();
            startFileUpload(regNo, studentName);
        });
    }

    // Camera capture method
    function startCameraCapture(regNo, studentName) {
        showToast('Capturing face images... Please look at the camera', 'info');
        addStudentForm.style.display = 'none';
        addStudentWebcam.style.display = 'block';
        addStudentWebcam.src = `/api/capture_faces/${regNo}`;

        setTimeout(async () => {
            showToast('✓ Face capture completed! Training model...', 'success');
            await trainAndRestore();
        }, 35000);
    }

    // File upload method
    function startFileUpload(regNo, studentName) {
        const input = document.createElement('input');
        input.type = 'file';
        input.multiple = true;
        input.accept = 'image/*';
        
        input.addEventListener('change', async (e) => {
            const files = Array.from(e.target.files);
            if (files.length === 0) {
                showToast('No files selected', 'error');
                return;
            }

            showToast(`Uploading ${files.length} images...`, 'info');
            addStudentForm.style.display = 'none';

            try {
                const formData = new FormData();
                files.forEach(file => formData.append('files', file));

                const uploadRes = await fetch(`/api/upload_faces/${regNo}`, {
                    method: 'POST',
                    body: formData
                });

                const uploadResult = await uploadRes.json();

                if (uploadRes.ok) {
                    showToast(`✓ ${uploadResult.message} (${uploadResult.uploaded} images)`, 'success');
                    showToast('Training model...', 'info');
                    await trainAndRestore();
                } else {
                    showToast(uploadResult.error || 'Upload failed', 'error');
                    addStudentForm.style.display = 'block';
                }
            } catch (err) {
                console.error(err);
                showToast('Upload error', 'error');
                addStudentForm.style.display = 'block';
            }
        });

        input.click();
    }

    // Common training and restore function
    async function trainAndRestore() {
        try {
            const trainRes = await fetch('/api/train', { method: 'POST' });
            const trainResult = await trainRes.json();

            if (trainRes.ok) {
                showToast(
                    `✓ Model trained! Students: ${trainResult.students}, Images: ${trainResult.images}`,
                    'success'
                );
            } else {
                showToast(trainResult.error || 'Training failed', 'error');
            }
        } catch (err) {
            console.error(err);
            showToast('Training error', 'error');
        } finally {
            addStudentWebcam.src = '';
            addStudentWebcam.style.display = 'none';
            addStudentForm.reset();
            addStudentForm.style.display = 'block';
            showToast('Ready to add another student or mark attendance', 'info');
        }
    }

    addStudentForm.addEventListener('submit', async (e) => {
        e.preventDefault();

        const payload = {
            "student-name": document.getElementById('student-name').value,
            "reg-number": document.getElementById('reg-number').value,
            "roll-number": document.getElementById('roll-number').value
        };

        const regNo = payload["reg-number"];
        const studentName = payload["student-name"];

        try {
            const response = await fetch('/api/add_student', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            const result = await response.json();

            if (!response.ok) {
                showToast(result.error || 'Failed to register student', 'error');
                return;
            }

            showToast(`✓ ${result.message}`, 'success');
            currentStudent = { regNo, studentName };
            showCaptureMethodModal(regNo, studentName);

        } catch (err) {
            console.error(err);
            showToast('Server error. Try again.', 'error');
        }
    });


    /* ================================
       TRAIN RECOGNISER
    ================================= */
    const trainModelBtn = document.getElementById('train-model-btn');
    const trainingAnimation = document.getElementById('training-animation');
    const trainingStats = document.getElementById('training-stats');
    const trainingMessage = document.getElementById('training-message');

    trainModelBtn.addEventListener('click', async () => {
        trainingAnimation.style.display = 'flex';
        trainingStats.style.display = 'grid';
        trainModelBtn.disabled = true;
        trainModelBtn.innerHTML = '<i data-feather="loader"></i> Training...';
        trainingMessage.textContent = 'Initializing training...';
        feather.replace();

        try {
            const response = await fetch('/api/train', { method: 'POST' });
            const result = await response.json();

            if (response.ok) {
                trainingMessage.textContent = `✓ Training completed successfully!`;
                document.getElementById('train-students').textContent = result.students || 0;
                document.getElementById('train-progress').textContent = '100%';
                showToast(`Model trained with ${result.students} students and ${result.images} images`, 'success');
                logger.info(`Training completed: ${result.students} students, ${result.images} images`);
            } else {
                const errorMsg = result.error || 'Training failed';
                trainingMessage.textContent = `✗ ${errorMsg}`;
                document.getElementById('train-students').textContent = result.students || 0;
                document.getElementById('train-progress').textContent = result.images || 0;
                showToast(errorMsg, 'error');
            }
        } catch (err) {
            console.error(err);
            trainingMessage.textContent = 'Error during training';
            showToast('Server error during training', 'error');
        } finally {
            trainingAnimation.style.display = 'none';
            trainModelBtn.disabled = false;
            trainModelBtn.innerHTML = '<i data-feather="play"></i> Start Training';
            feather.replace();
        }
    });


    /* ================================
       MARK ATTENDANCE
    ================================= */
    function startMarkAttendanceStream() {
        markAttendanceWebcam.style.display = 'block';
        markAttendanceWebcam.src = '/api/mark_attendance';
    }


    /* ================================
       VIEW ATTENDANCE
    ================================= */
    const attendanceBody = document.querySelector('.attendance-table tbody');
    const downloadExcelBtn = document.getElementById('download-excel');
    const searchBar = document.getElementById('search-bar');
    const dateFilter = document.getElementById('date-filter');

    let allAttendanceData = [];

    async function fetchAttendanceData() {
        try {
            const response = await fetch('/api/attendance');
            const data = await response.json();

            allAttendanceData = data;
            renderAttendanceTable(data);
            updateDashboardStats();

        } catch (err) {
            console.error(err);
            showToast('Failed to load attendance', 'error');
        }
    }

    function renderAttendanceTable(data) {
        attendanceBody.innerHTML = '';

        data.forEach(item => {
            const row = document.createElement('tr');
            const statusClass = item.Status ? item.Status.toLowerCase() : 'present';
            const statusBadge = `<span class="status-badge status-${statusClass}">${item.Status || 'Present'}</span>`;
            
            row.innerHTML = `
                <td><input type="checkbox"></td>
                <td>${item.RegNo}</td>
                <td>${item.Name}</td>
                <td>${item.CourseCode || '-'}</td>
                <td>${item.Section || '-'}</td>
                <td>${item.Date}</td>
                <td>${item.Time}</td>
                <td>${statusBadge}</td>
            `;
            attendanceBody.appendChild(row);
        });
    }

    // Search functionality
    searchBar.addEventListener('input', (e) => {
        const query = e.target.value.toLowerCase();
        const filtered = allAttendanceData.filter(item => 
            item.Name.toLowerCase().includes(query) || 
            item.RegNo.toLowerCase().includes(query)
        );
        renderAttendanceTable(filtered);
    });

    // Date filter functionality
    dateFilter.addEventListener('change', (e) => {
        const selectedDate = e.target.value;
        if (selectedDate) {
            const filtered = allAttendanceData.filter(item => item.Date === selectedDate);
            renderAttendanceTable(filtered);
        } else {
            renderAttendanceTable(allAttendanceData);
        }
    });

    downloadExcelBtn.addEventListener('click', () => {
        const course_code = document.getElementById('attendance-course')?.value || '';
        const section = document.getElementById('attendance-section')?.value || '';
        let url = '/download_attendance';
        if (course_code) url += `?course_code=${course_code}`;
        if (section) url += `${course_code ? '&' : '?'}section=${section}`;
        window.location.href = url;
    });

    // Initial load (no auto-refresh on page load - only when viewing attendance section)
    fetchAttendanceData();

    /* ================================
       COURSE MANAGEMENT
    ================================= */
    const addCourseForm = document.getElementById('add-course-form');
    
    addCourseForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const payload = {
            course_code: document.getElementById('course-code').value.toUpperCase(),
            course_name: document.getElementById('course-name').value,
            credit: parseInt(document.getElementById('course-credit').value)
        };

        try {
            const response = await fetch('/api/courses', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            const result = await response.json();

            if (response.ok) {
                showToast(`✓ Course ${payload.course_code} added successfully`, 'success');
                addCourseForm.reset();
                loadCourses();
                loadSectionsManagement(); // Refresh sections dropdown too
            } else {
                showToast(result.error || 'Failed to add course', 'error');
            }
        } catch (err) {
            console.error(err);
            showToast('Error adding course', 'error');
        }
    });

    /* ================================
       SECTION MANAGEMENT
    ================================= */
    const addSectionForm = document.getElementById('add-section-form');
    
    addSectionForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const payload = {
            course_code: document.getElementById('section-course').value.toUpperCase(),
            section: document.getElementById('section-name').value.toUpperCase(),
            instructor: document.getElementById('section-instructor').value,
            time_start: document.getElementById('section-start-time').value,
            time_end: document.getElementById('section-end-time').value
        };

        try {
            const response = await fetch('/api/sections', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            const result = await response.json();

            if (response.ok) {
                showToast(`✓ Section ${payload.section} added successfully`, 'success');
                addSectionForm.reset();
                loadSectionsManagement();
                loadCoursesForAttendance();
            } else {
                showToast(result.error || 'Failed to add section', 'error');
            }
        } catch (err) {
            console.error(err);
            showToast('Error adding section', 'error');
        }
    });

    /* ================================
       LOAD COURSES
    ================================= */
    async function loadCourses() {
        try {
            const response = await fetch('/api/courses');
            const courses = await response.json();
            
            const coursesList = document.getElementById('courses-list');
            coursesList.innerHTML = '';
            
            if (courses.length === 0) {
                coursesList.innerHTML = '<p style="color: #718096;">No courses yet.</p>';
                return;
            }
            
            courses.forEach(course => {
                const courseCard = document.createElement('div');
                courseCard.className = 'course-card';
                courseCard.style.cssText = 'display: grid; grid-template-columns: 1fr auto; gap: 1rem; padding: 0.75rem; margin-bottom: 0.5rem; background: #f0f4f8; border-radius: 0.5rem;';
                courseCard.innerHTML = `
                    <div>
                        <strong>${course.CourseCode}</strong>
                        <p style="margin: 0.25rem 0; color: #718096; font-size: 0.9rem;">${course.CourseName}</p>
                        <p style="margin: 0.25rem 0; color: #718096; font-size: 0.85rem;">Credit: ${course.Credit}</p>
                    </div>
                `;
                coursesList.appendChild(courseCard);
            });
        } catch (err) {
            console.error(err);
            showToast('Failed to load courses', 'error');
        }
    }

    /* ================================
       LOAD SECTIONS FOR MANAGEMENT
    ================================= */
    async function loadSectionsManagement() {
        try {
            // Load courses dropdown in form
            const response = await fetch('/api/courses');
            const courses = await response.json();
            
            const sectionCourseSelect = document.getElementById('section-course');
            sectionCourseSelect.innerHTML = '<option value="">Select Course...</option>';
            
            courses.forEach(course => {
                const option = document.createElement('option');
                option.value = course.CourseCode;
                option.textContent = `${course.CourseCode} - ${course.CourseName}`;
                sectionCourseSelect.appendChild(option);
            });
            
            // Load sections list
            const sectionsResponse = await fetch('/api/sections');
            const sections = await sectionsResponse.json();
            
            const sectionsList = document.getElementById('sections-list');
            sectionsList.innerHTML = '';
            
            if (sections.length === 0) {
                sectionsList.innerHTML = '<p style="color: #718096;">No sections yet.</p>';
                return;
            }
            
            sections.forEach(section => {
                const sectionCard = document.createElement('div');
                sectionCard.className = 'section-card';
                sectionCard.style.cssText = 'padding: 0.75rem; margin-bottom: 0.5rem; background: #f0f4f8; border-radius: 0.5rem; border-left: 4px solid #2563eb;';
                sectionCard.innerHTML = `
                    <div style="display: grid; grid-template-columns: 1fr auto; gap: 1rem; align-items: center;">
                        <div>
                            <strong>${section.SectionID}</strong>
                            <p style="margin: 0.25rem 0; color: #718096; font-size: 0.9rem;">Instructor: ${section.Instructor}</p>
                            <p style="margin: 0.25rem 0; color: #718096; font-size: 0.85rem;">Time: ${section.TimeStart} - ${section.TimeEnd}</p>
                        </div>
                    </div>
                `;
                sectionsList.appendChild(sectionCard);
            });
        } catch (err) {
            console.error(err);
            showToast('Failed to load sections', 'error');
        }
    }

    /* ================================
       LOAD COURSES FOR ATTENDANCE
    ================================= */
    async function loadCoursesForAttendance() {
        try {
            const response = await fetch('/api/courses');
            const courses = await response.json();
            
            const courseSelect = document.getElementById('attendance-course');
            courseSelect.innerHTML = '<option value="">Select Course...</option>';
            
            courses.forEach(course => {
                const option = document.createElement('option');
                option.value = course.CourseCode;
                option.textContent = `${course.CourseCode} - ${course.CourseName}`;
                courseSelect.appendChild(option);
            });

            // Event listener for course change
            courseSelect.addEventListener('change', loadSectionsForAttendance);
        } catch (err) {
            console.error(err);
            showToast('Failed to load courses', 'error');
        }
    }

    /* ================================
       LOAD SECTIONS FOR ATTENDANCE
    ================================= */
    async function loadSectionsForAttendance() {
        const courseCode = document.getElementById('attendance-course').value;
        const sectionSelect = document.getElementById('attendance-section');
        
        sectionSelect.innerHTML = '<option value="">Select Section...</option>';
        
        if (!courseCode) {
            document.getElementById('time-slot').textContent = '-';
            document.getElementById('instructor-name').textContent = '-';
            return;
        }

        try {
            const response = await fetch('/api/sections');
            const allSections = await response.json();
            
            // Filter sections for selected course
            const courseSections = allSections.filter(s => s.CourseCode === courseCode);
            
            courseSections.forEach(section => {
                const option = document.createElement('option');
                option.value = section.Section;
                option.textContent = `Section ${section.Section}`;
                option.dataset.instructor = section.Instructor;
                option.dataset.timeStart = section.TimeStart;
                option.dataset.timeEnd = section.TimeEnd;
                sectionSelect.appendChild(option);
            });

            // Event listener for section change
            sectionSelect.addEventListener('change', (e) => {
                const selected = e.target.options[e.target.selectedIndex];
                document.getElementById('time-slot').textContent = selected.dataset.timeStart + ' - ' + selected.dataset.timeEnd;
                document.getElementById('instructor-name').textContent = selected.dataset.instructor;
            });
        } catch (err) {
            console.error(err);
            showToast('Failed to load sections', 'error');
        }
    }

    /* ================================
       ATTENDANCE FORM SUBMISSION
    ================================= */
    const attendanceSelectionForm = document.getElementById('attendance-selection-form');
    
    attendanceSelectionForm.addEventListener('submit', (e) => {
        e.preventDefault();
        
        const courseCode = document.getElementById('attendance-course').value;
        const section = document.getElementById('attendance-section').value;
        
        if (!courseCode || !section) {
            showToast('Please select both course and section', 'error');
            return;
        }
        
        // Hide form, show camera
        attendanceSelectionForm.parentElement.style.display = 'none';
        document.getElementById('attendance-camera-section').style.display = 'block';
        
        // Display session info
        document.getElementById('display-course').textContent = courseCode;
        document.getElementById('display-section').textContent = section;
        document.getElementById('display-time').textContent = document.getElementById('time-slot').textContent;
        
        // Start attendance stream
        startMarkAttendanceStream(courseCode, section);
        
        showToast(`✓ Started attendance for ${courseCode} - Section ${section}`, 'info');
    });

    /* ================================
       START ATTENDANCE STREAM
    ================================= */
    function startMarkAttendanceStream(courseCode, section) {
        markAttendanceWebcam.src = `/api/mark_attendance?course_code=${courseCode}&section=${section}`;
    }

    // Stop button handler
    document.getElementById('stop-attendance').addEventListener('click', () => {
        markAttendanceWebcam.src = '';
        document.getElementById('attendance-camera-section').style.display = 'none';
        document.getElementById('attendance-selection-form').parentElement.style.display = 'block';
        document.getElementById('attendance-selection-form').reset();
        document.getElementById('attendance-section').innerHTML = '<option value="">Select Section...</option>';
        document.getElementById('time-slot').textContent = '-';
        document.getElementById('instructor-name').textContent = '-';
        showToast('Attendance marking stopped', 'info');
    });
});


/* ================================
   TOAST NOTIFICATION
================================= */
function showToast(message, type = 'info') {
    const toast = document.getElementById('toast-notification');
    const toastMessage = toast.querySelector('.toast-message');
    toastMessage.textContent = message;
    toast.className = `toast show ${type}`;
    setTimeout(() => {
        toast.classList.remove('show');
    }, 4000);
}
