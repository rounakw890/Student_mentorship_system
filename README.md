Mentor-Student SystemProject OverviewThis is a web application built with the Flask framework designed to facilitate communication and academic query resolution between students and their assigned mentors. The system provides a centralized platform for students to submit queries and for mentors to manage, respond to, and resolve them efficiently.FeaturesFor StudentsQuery Submission: Students can raise queries on specific topics and attach supporting documents.Mentor Assignment: Queries are automatically routed to the student's assigned mentor.Status Tracking: Students can track the status of their queries (e.g., pending, solved, reopened).Mentor Rating: Students can provide ratings and feedback for their mentors on resolved queries.Reopen Query: If a student is not satisfied with a solution, they can reopen the query for further assistance.For MentorsDashboard: A centralized dashboard provides a summary of all assigned queries, including pending and solved counts.Query Management: Mentors can view detailed query information, including student details and attachments.Respond & Resolve: A simple interface to provide a detailed response and mark a query as 'solved'.Forward to HOD: Mentors can forward complex or unresolved queries to their Head of Department (HOD).Ratings & Profile: Mentors can view their profile summary and a detailed history of ratings and feedback from students.For HODDashboard: A dedicated view to manage queries that have been forwarded by mentors.Query Resolution: HODs can provide responses to escalated queries.Technology StackBackend: Flask (Python)Database: MySQLFrontend: HTML, CSS, Bootstrap, Jinja2Email Service: Flask-Mail for sending notificationsSecurity: Bcrypt for password hashing, Werkzeug for secure file uploadsGetting StartedPrerequisitesPython 3.xMySQL DatabaseA configured email account for Flask-Mail (e.g., a Gmail account with "App Passwords" enabled).Setup InstructionsClone the Repositorygit clone [https://github.com/your-username/mentor-student-system.git](https://github.com/your-username/mentor-student-system.git)
cd mentor-student-system
Create a Virtual Environmentpython -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
Install Dependenciespip install Flask Flask-Bcrypt Flask-Mail mysql-connector-python
Database ConfigurationCreate a config.py file and add your database and email credentials.Example config.py:class Config:
    SECRET_KEY = 'your_secret_key'
    # MySQL Configuration
    DB_HOST = 'localhost'
    DB_USER = 'your_mysql_user'
    DB_PASSWORD = 'your_mysql_password'
    DB_NAME = 'your_database_name'
    # Flask-Mail Configuration
    MAIL_SERVER = 'smtp.gmail.com'
    MAIL_PORT = 587
    MAIL_USE_TLS = True
    MAIL_USERNAME = 'your_email@gmail.com'
    MAIL_PASSWORD = 'your_app_password'
    MAIL_DEFAULT_SENDER = 'your_email@gmail.com'
Run the Applicationpython app.py
The application will run on http://127.0.0.1:5000.LicenseThis project is open-source and available under the MIT License.ContributingWe welcome contributions! Please feel free to open issues or submit pull requests.
