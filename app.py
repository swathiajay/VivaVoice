import streamlit as st

from modules.database import (
    initialize_database,
    authenticate_student,
    register_student
)


# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="VivaVoice | Student Learning Portal",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)


# =====================================================
# 2. DATABASE INITIALIZATION
# =====================================================

initialize_database()


# =====================================================
# 3. SESSION STATE
# =====================================================

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if "student" not in st.session_state:
    st.session_state.student = None


# =====================================================
# 4. APPLICATION STYLING
# =====================================================

st.markdown(
    """
    <style>

    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
        max-width: 1400px;
    }

    [data-testid="stSidebar"] {
        min-width: 270px;
    }

    .stButton button {
        border-radius: 8px;
        font-weight: 600;
    }

    </style>
    """,
    unsafe_allow_html=True
)


# =====================================================
# 5. LOGIN AND REGISTRATION PAGE
# =====================================================

def authentication_page():

    st.title("🎓 VivaVoice")

    st.subheader(
        "AI-Powered Practical Exam & Viva Assistant"
    )

    st.write(
        "Your personal learning portal for practical "
        "examination and viva preparation."
    )

    st.divider()

    left, center, right = st.columns([1, 1.5, 1])

    with center:

        login_tab, register_tab = st.tabs(
            ["🔐 Student Login", "📝 Register"]
        )

        # ---------------------------------------------
        # STUDENT LOGIN
        # ---------------------------------------------

        with login_tab:

            st.subheader("Welcome Back!")

            st.write(
                "Login to access your student portal."
            )

            with st.form("student_login_form"):

                student_id = st.text_input(
                    "Student ID",
                    placeholder="Enter your Student ID"
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password"
                )

                login_button = st.form_submit_button(
                    "Login",
                    use_container_width=True
                )

            if login_button:

                if not student_id.strip() or not password:

                    st.error(
                        "Please enter your Student ID and password."
                    )

                else:

                    try:

                        logged_in_student = authenticate_student(
                            student_id.strip(),
                            password
                        )

                        if logged_in_student:

                            st.session_state.authenticated = True

                            st.session_state.student = logged_in_student

                            st.success("Login successful!")

                            st.rerun()

                        else:

                            st.error(
                                "Invalid Student ID or password."
                            )

                    except Exception as error:

                        st.error(
                            f"Login failed: {error}"
                        )

        # ---------------------------------------------
        # STUDENT REGISTRATION
        # ---------------------------------------------

        with register_tab:

            st.subheader("Create Student Account")

            st.write(
                "Register to start your viva practice."
            )

            with st.form("student_registration_form"):

                full_name = st.text_input(
                    "Full Name",
                    placeholder="Enter your full name"
                )

                new_student_id = st.text_input(
                    "Student ID",
                    placeholder="Enter your college Student ID"
                )

                new_password = st.text_input(
                    "Create Password",
                    type="password",
                    placeholder="Minimum 8 characters"
                )

                confirm_password = st.text_input(
                    "Confirm Password",
                    type="password",
                    placeholder="Re-enter your password"
                )

                register_button = st.form_submit_button(
                    "Create Account",
                    use_container_width=True
                )

            if register_button:

                if not all([
                    full_name.strip(),
                    new_student_id.strip(),
                    new_password,
                    confirm_password
                ]):

                    st.error(
                        "Please complete all fields."
                    )

                elif new_password != confirm_password:

                    st.error(
                        "Passwords do not match."
                    )

                else:

                    try:

                        register_student(
                            new_student_id.strip(),
                            full_name.strip(),
                            new_password
                        )

                        logged_in_student = authenticate_student(
                            new_student_id.strip(),
                            new_password
                        )

                        if logged_in_student:

                            st.session_state.authenticated = True

                            st.session_state.student = logged_in_student

                            st.success(
                                "Registration successful!"
                            )

                            st.rerun()

                        else:

                            st.error(
                                "Account created. Please log in."
                            )

                    except ValueError as error:

                        st.error(str(error))

                    except Exception as error:

                        st.error(
                            f"Registration failed: {error}"
                        )

    st.divider()

    st.caption("Student Login Portal")


# =====================================================
# 6. DEFINE APPLICATION PAGES
# =====================================================

home = st.Page(
    "pages/home.py",
    title="Home",
    icon="🏠",
    default=True
)

student_dashboard = st.Page(
    "pages/student_dashboard.py",
    title="Student Dashboard",
    icon="🎓"
)

lab_analyzer = st.Page(
    "pages/lab_analyzer.py",
    title="Lab Analyzer",
    icon="📚"
)

viva_examiner = st.Page(
    "pages/viva_examiner.py",
    title="Viva Examiner",
    icon="🎓"
)

code_practice = st.Page(
    "pages/code_practice.py",
    title="Code Practice",
    icon="💻"
)

performance = st.Page(
    "pages/performance.py",
    title="Performance",
    icon="📊"
)

login_page = st.Page(
    authentication_page,
    title="Student Login",
    icon="🔐"
)


# =====================================================
# 7. HIDDEN STREAMLIT NAVIGATION
# =====================================================

if st.session_state.authenticated:

    navigation = st.navigation(
        [
            home,
            student_dashboard,
            lab_analyzer,
            viva_examiner,
            code_practice,
            performance
        ],
        position="hidden"
    )

else:

    navigation = st.navigation(
        [login_page],
        position="hidden"
    )


# =====================================================
# 8. CUSTOM STUDENT SIDEBAR
# =====================================================

if st.session_state.authenticated:

    student = st.session_state.get("student") or {}

    student_name = str(
        student.get("full_name") or "Student"
    ).strip()

    student_id = str(
        student.get("student_id") or "Not available"
    )

    with st.sidebar:

        # ---------------------------------------------
        # STUDENT PROFILE
        # ---------------------------------------------

        st.subheader("👤 Student Profile")

        # Profile photo uploader

        with st.expander("📷 Upload / Change Photo"):

            profile_photo = st.file_uploader(
                "Choose your profile photo",
                type=["png", "jpg", "jpeg", "webp"],
                key="student_profile_photo"
            )

        # Display profile photo or default avatar

        if profile_photo is not None:

            st.image(
                profile_photo,
                width=110
            )

        else:

            initials = "".join(
                part[0]
                for part in student_name.split()
                if part
            )[:2].upper()

            st.markdown(
                f"<div style='font-size:65px;text-align:center;padding:8px;'>{initials or '👤'}</div>",
                unsafe_allow_html=True
            )

        st.write(f"**Name:** {student_name}")

        st.write(f"**Student ID:** {student_id}")

        st.divider()

        # ---------------------------------------------
        # MAIN
        # ---------------------------------------------

        st.markdown("### MAIN")

        st.page_link(
            "pages/home.py",
            label="Home",
            icon="🏠"
        )

        st.divider()

        # ---------------------------------------------
        # STUDENT LEARNING
        # ---------------------------------------------

        st.markdown("### STUDENT LEARNING")

        st.page_link(
            "pages/student_dashboard.py",
            label="Student Dashboard",
            icon="🎓"
        )

        st.page_link(
            "pages/lab_analyzer.py",
            label="Lab Analyzer",
            icon="📚"
        )

        st.page_link(
            "pages/viva_examiner.py",
            label="Viva Examiner",
            icon="🎓"
        )

        st.page_link(
            "pages/code_practice.py",
            label="Code Practice",
            icon="💻"
        )

        st.divider()

        # ---------------------------------------------
        # REPORTS & ANALYTICS
        # ---------------------------------------------

        st.markdown("### REPORTS & ANALYTICS")

        st.page_link(
            "pages/performance.py",
            label="Performance",
            icon="📊"
        )

        st.divider()

        # ---------------------------------------------
        # LOGOUT
        # ---------------------------------------------

        if st.button(
            "🚪 Logout",
            use_container_width=True
        ):

            st.session_state.authenticated = False

            st.session_state.student = None

            st.session_state.pop(
                "student_profile_photo",
                None
            )

            st.rerun()


# =====================================================
# 9. RUN APPLICATION
# =====================================================

navigation.run()