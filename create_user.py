"""создает пользователя для входа в систему (например, первого админа)
"""
from getpass import getpass

from sqlmodel import Session

from app.db import engine
from app.models import Role, User
from app.repositories.users import RoleRepository, UserRepository
from app.security import hash_password

engine.echo = False


def main() -> None:
    """спрашивает логин, пароль и роль и создает пользователя в базе"""
    with Session(engine) as session:
        users = UserRepository(session)
        roles = RoleRepository(session)

        print("Роли в таблице roles:", [role.name for role in roles.list_all()])

        username = input("Логин: ").strip()
        password = getpass("Пароль: ")
        role_name = input("Роль (admin / security / employee): ").strip()

        if users.get_by_username(username) is not None:
            print("Такой логин уже есть")
            return

        role = roles.get_by_name(role_name)
        if role is None:
            answer = input(f"Роли '{role_name}' нет. Создать? (y/n): ")
            if answer.lower() != "y":
                return
            role = roles.save(Role(name=role_name))

        users.save(User(username=username, password_hash=hash_password(password), role_id=role.id))
        print("Пользователь создан")


if __name__ == "__main__":
    main()
