# 🔐 Password Manager

A secure password manager written in Python that stores credentials in an encrypted vault.

---

# Features:

### Password Vault
* Secure vault protected by a master password
* AES encryption for stored passwords
* Secure password hashing
* Automatic vault locking after inactivity

### Password Management
* Add new passwords
* View saved passwords
* Edit existing passwords
* Delete passwords
* Search by website or username

### Password Generator
* Generate secure random passwords
* Custom password length
* Include/exclude symbols, numbers, uppercase, and lowercase letters

### Database
* Local SQLite database
* Encrypted password storage
* Automatic database initialization

### Security
* Password hashing
* Encryption key management
* No plaintext password storage
* Secure random number generation

### Developer Features
* Unit tests
* Type hints
* Logging
* Configuration through environment variables
* Clean project architecture

---

# Technologies
* Python 3
* SQLite
* cryptography
* pytest
* Ruff
* Black
* GitHub Actions

---

# Project Structure
```text
password-manager/
│
├── app/
│   ├── auth.py
│   ├── crypto.py
│   ├── database.py
│   ├── manager.py
│   ├── generator.py
│   ├── models.py
│   └── utils.py
│
├── tests/
├── docs/
├── requirements.txt
├── README.md
├── LICENSE
└── .gitignore
```

---

# Roadmap

## Phase 1 – Project Setup
* [X] Create project structure
* [X] Configure virtual environment
* [ ] Install dependencies
* [ ] Configure Git

---

## Phase 2 – Database
* [ ] Design database schema
* [ ] Create SQLite database
* [ ] Create tables
* [ ] Test database connection

---

## Phase 3 – Security
* [ ] Create master password
* [ ] Hash master password
* [ ] Generate encryption key
* [ ] Encrypt stored passwords
* [ ] Decrypt stored passwords

---

## Phase 4 – Password Management
* [ ] Add password
* [ ] View passwords
* [ ] Edit password
* [ ] Delete password
* [ ] Search passwords

---

## Phase 5 – Password Generator
* [ ] Generate random passwords
* [ ] Configure password options
* [ ] Evaluate password strength

---

## Phase 6 – User Interface
* [ ] Build CLI interface
* [ ] Add command-line arguments
* [ ] Improve error messages

---

## Phase 7 – Testing
* [ ] Database tests
* [ ] Encryption tests
* [ ] Password manager tests
* [ ] CLI tests

---

## Phase 8 – Polish
* [ ] Improve documentation
* [ ] Refactor code
* [ ] Add logging
* [ ] Optimize performance

---

## Phase 9 – Future Features
* [ ] Export encrypted backups
* [ ] Import backups
* [ ] Multiple vaults
* [ ] GUI
* [ ] Browser extension
* [ ] Cloud synchronization

---

# License
MIT License
