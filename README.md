# Mentor-Student System

### 🖥️ Project Overview

This is a comprehensive web application built with the Flask framework to facilitate seamless communication and academic query resolution between students and their assigned mentors. The system provides a centralized platform for students to submit queries and for mentors to efficiently manage, respond to, and resolve them.

---

### 🚀 Key Features

#### For Students

* **Query Submission:** Students can submit detailed queries on specific academic or project topics and attach supporting documents.
* **Automated Routing:** Queries are automatically routed to the student's pre-assigned mentor for streamlined support.
* **Status Tracking:** A personal dashboard allows students to track the status of their queries in real-time (e.g., pending, solved, reopened).
* **Mentor Ratings:** Students can provide valuable ratings and feedback on the quality of a mentor's response once a query is resolved.
* **Query Reopening:** If a student is not fully satisfied with a solution, they have the option to reopen the query for further assistance.

#### For Mentors

* **Dashboard:** A centralized dashboard provides a clear overview of all assigned queries, with key metrics like pending, solved, and forwarded counts.
* **Query Management:** Mentors can view detailed query information, including student details, query history, and attachments.
* **Respond & Resolve:** A straightforward interface allows mentors to provide a comprehensive response and mark a query as 'solved' with a single click.
* **Forward to HOD:** For complex or unresolved issues, mentors can easily forward queries to the Head of Department (HOD) with a detailed reason.
* **Ratings & Profile:** Mentors have a dedicated section to view their profile summary and a detailed history of ratings and feedback received from students.

#### For HODs (Heads of Department)

* **Dashboard:** A dedicated dashboard for HODs to manage and review queries that have been escalated by mentors.
* **Query Resolution:** HODs can step in to provide responses to complex queries that require their expertise.

---

### 🛠️ Technology Stack

| Category     | Technologies                                                                |
| :----------- | :-------------------------------------------------------------------------- |
| **Backend** | Flask (Python)                                                              |
| **Database** | MySQL                                                                       |
| **Frontend** | HTML, CSS, Bootstrap, Jinja2                                                |
| **Security** | Bcrypt for password hashing, Werkzeug for secure file uploads               |
| **Email** | Flask-Mail for sending automated notifications (e.g., query status updates) |

---

### 🚀 Getting Started

#### Prerequisites

* Python 3.x
* MySQL Database
* A configured email account for Flask-Mail (e.g., a Gmail account with "App Passwords" enabled).

#### Setup Instructions

1.  **Clone the Repository**

    ```bash
    git clone [https://github.com/your-username/mentor-student-system.git](https://github.com/your-username/mentor-student-system.git)
    cd mentor-student-system
    ```

2.  **Create a Virtual Environment**

    ```bash
    python -m venv venv
    source venv/bin/activate  # On Windows: venv\Scripts\activate
    ```

3.  **Install Dependencies**

    ```bash
    pip install Flask Flask-Bcrypt Flask-Mail mysql-connector-python
    ```

4.  **Database Configuration**

    * Create a `config.py` file in the project's root directory.
    * Add your database and email credentials to this file:

    ```python
    class Config:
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
        MAIL_PASSWORD = 'your_app_password' # Use an App Password for Gmail
        MAIL_DEFAULT_SENDER = 'your_email@gmail.com'
    ```

5.  **Run the Application**

    ```bash
    python app.py
    ```

    The application will be accessible at `http://127.0.0.1:5000`.

---

### 📜 License

This project is open-source and available under the MIT License.

### 🤝 Contributing

We welcome contributions! If you would like to contribute, please feel free to open issues or submit pull requests.
```eof
