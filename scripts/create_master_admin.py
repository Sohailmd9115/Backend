
from getpass import getpass

from app.database.connection import SessionLocal
from app.models import User
from app.auth.security import hash_password


def create_master_admin():
    db = SessionLocal()

    try:
        print("\n===== HIREIQ MASTER ADMIN SETUP =====\n")

        full_name = input("Enter Master Admin name: ").strip()
        email = input("Enter Master Admin email: ").strip().lower()

        if not full_name or not email:
            print("Name and email are required.")
            return

        existing_user = db.query(User).filter(
            User.email == email
        ).first()

        if existing_user:
            print("An account with this email already exists.")
            return

        password = getpass("Enter password (minimum 8 characters): ")
        confirm_password = getpass("Confirm password: ")

        if len(password) < 8:
            print("Password must contain at least 8 characters.")
            return

        if password != confirm_password:
            print("Passwords do not match.")
            return

        admin = User(
            full_name=full_name,
            email=email,
            password_hash=hash_password(password),
            role="MASTER_ADMIN",
            company_id=None,
            status="ACTIVE"
        )

        db.add(admin)
        db.commit()

        print("\nMaster Admin created successfully!")
        print("Name:", admin.full_name)
        print("Email:", admin.email)
        print("Role:", admin.role)

    except Exception as error:
        db.rollback()
        print("Error creating Master Admin:", error)

    finally:
        db.close()


if __name__ == "__main__":
    create_master_admin()
