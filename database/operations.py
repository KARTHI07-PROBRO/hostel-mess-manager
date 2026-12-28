"""Pass a connection from database.transaction. Reads return sqlite3.Row objects."""
USER_FIELDS = """user_id,username,role,is_active,failed_attempts,locked_until,
                 created_at,updated_at"""


def _hash_bytes(value):
    if isinstance(value, str):
        return value.encode("utf-8")
    if not isinstance(value, bytes):
        raise TypeError("Expected bcrypt bytes or text")
    return value


def _change(db, sql, args):
    if db.execute(sql, args).rowcount != 1:
        raise ValueError("Record missing or change not allowed in current state")


def create_user(db, username, password_hash, role):
    return db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                      (username, _hash_bytes(password_hash), role)).lastrowid


def get_user_by_username(db, username):
    return db.execute(f"SELECT {USER_FIELDS} FROM users WHERE username=?", (username,)).fetchone()


def get_user_by_id(db, user_id):
    return db.execute(f"SELECT {USER_FIELDS} FROM users WHERE user_id=?", (user_id,)).fetchone()


def update_password_hash(db, user_id, password_hash):
    _change(db, "UPDATE users SET password_hash=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (_hash_bytes(password_hash), user_id))


def set_active(db, user_id, active):
    _change(db, "UPDATE users SET is_active=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (active, user_id))


def update_failed_attempts(db, user_id, attempts, locked_until=None):
    _change(db, """UPDATE users SET failed_attempts=?,locked_until=?,updated_at=CURRENT_TIMESTAMP
                   WHERE user_id=?""", (attempts, locked_until, user_id))


def add_student(db, user_id, registration_number, full_name, room_number, department, academic_year):
    return db.execute("""INSERT INTO students(user_id,registration_number,full_name,room_number,
                       department,academic_year) VALUES(?,?,?,?,?,?)""",
                      (user_id, registration_number, full_name, room_number,
                       department, academic_year)).lastrowid


def update_student(db, student_id, registration_number, full_name, room_number, department, academic_year):
    _change(db, """UPDATE students SET registration_number=?,full_name=?,room_number=?,
                   department=?,academic_year=? WHERE student_id=?""",
            (registration_number, full_name, room_number, department, academic_year, student_id))


def get_student(db, student_id):
    return db.execute("SELECT * FROM students WHERE student_id=?", (student_id,)).fetchone()


def search_students(db, term):
    return db.execute("""SELECT * FROM students WHERE instr(lower(full_name),lower(?))
                       OR instr(lower(registration_number),lower(?)) ORDER BY full_name""",
                      (term, term)).fetchall()


ACTIVE = " FROM students s INNER JOIN users u USING(user_id) WHERE u.is_active=1 AND u.role='student'"


def list_active_students(db):
    return db.execute("SELECT s.*" + ACTIVE + " ORDER BY s.full_name").fetchall()


def count_active_students(db):
    return db.execute("SELECT COUNT(*)" + ACTIVE).fetchone()[0]


def add_meal(db, meal_date, meal_type, food_items, deadline, serving_size_kg, buffer_percentage=0):
    return db.execute("""INSERT INTO menu(meal_date,meal_type,food_items,booking_deadline,
                       serving_size_kg,buffer_percentage) VALUES(?,?,?,?,?,?)""",
                      (meal_date, meal_type, food_items, deadline, serving_size_kg,
                       buffer_percentage)).lastrowid


def update_meal(db, menu_id, meal_date, meal_type, food_items, deadline, serving_size_kg, buffer_percentage):
    _change(db, """UPDATE menu SET meal_date=?,meal_type=?,food_items=?,booking_deadline=?,
                   serving_size_kg=?,buffer_percentage=? WHERE menu_id=?""",
            (meal_date, meal_type, food_items, deadline, serving_size_kg, buffer_percentage, menu_id))


def _menu(db, start, offset):
    return db.execute("""SELECT * FROM menu WHERE meal_date BETWEEN ? AND date(?,?)
                       ORDER BY meal_date, CASE meal_type WHEN 'Breakfast' THEN 1
                       WHEN 'Lunch' THEN 2 ELSE 3 END""", (start, start, offset)).fetchall()


def daily_menu(db, day):
    return _menu(db, day, "+0 days")


def weekly_menu(db, start):
    return _menu(db, start, "+6 days")


def confirm_booking(db, student_id, menu_id):
    return db.execute("INSERT INTO attendance(student_id,menu_id) VALUES(?,?)",
                      (student_id, menu_id)).lastrowid


def cancel_booking(db, student_id, menu_id):
    _change(db, """UPDATE attendance SET booking_status='Cancelled',updated_at=CURRENT_TIMESTAMP
                   WHERE student_id=? AND menu_id=? AND attended IS NULL
                   AND booking_status='Confirmed'""", (student_id, menu_id))


def reconfirm_booking(db, student_id, menu_id):
    _change(db, """UPDATE attendance SET booking_status='Confirmed',booked_at=CURRENT_TIMESTAMP,
                   updated_at=CURRENT_TIMESTAMP WHERE student_id=? AND menu_id=?
                   AND booking_status='Cancelled'""", (student_id, menu_id))


def record_attendance(db, student_id, menu_id, attended):
    if attended is None:
        raise ValueError("Specify presence or absence")
    _change(db, """UPDATE attendance SET attended=?,updated_at=CURRENT_TIMESTAMP
                   WHERE student_id=? AND menu_id=? AND booking_status='Confirmed'""",
            (attended, student_id, menu_id))


def attendance_history(db, student_id):
    return db.execute("""SELECT a.*,m.meal_date,m.meal_type FROM attendance a
                       INNER JOIN menu m USING(menu_id) WHERE student_id=?
                       ORDER BY meal_date DESC,menu_id""", (student_id,)).fetchall()


def count_confirmed(db, menu_id):
    return db.execute("""SELECT COUNT(*) FROM attendance WHERE menu_id=?
                       AND booking_status='Confirmed'""", (menu_id,)).fetchone()[0]


def count_actual(db, menu_id):
    return db.execute("SELECT COUNT(*) FROM attendance WHERE menu_id=? AND attended=1",
                      (menu_id,)).fetchone()[0]


def record_preparation(db, menu_id, expected_count, prepared_kg, cost_per_kg_paise):
    return db.execute("""INSERT INTO food_preparation(menu_id,expected_count,prepared_kg,
                       cost_per_kg_paise) VALUES(?,?,?,?)""",
                      (menu_id, expected_count, prepared_kg, cost_per_kg_paise)).lastrowid


def update_preparation(db, preparation_id, expected_count, prepared_kg, cost_per_kg_paise):
    _change(db, """UPDATE food_preparation SET expected_count=?,prepared_kg=?,cost_per_kg_paise=?
                   WHERE preparation_id=?""",
            (expected_count, prepared_kg, cost_per_kg_paise, preparation_id))


def record_wastage(db, preparation_id, wasted_kg, reason=None):
    return db.execute("INSERT INTO food_wastage(preparation_id,wasted_kg,reason) VALUES(?,?,?)",
                      (preparation_id, wasted_kg, reason)).lastrowid


def update_wastage(db, waste_id, wasted_kg, reason=None):
    _change(db, "UPDATE food_wastage SET wasted_kg=?,reason=? WHERE waste_id=?",
            (wasted_kg, reason, waste_id))


def food_records(db, menu_id):
    return db.execute("""SELECT p.*,w.waste_id,w.wasted_kg,w.reason,w.recorded_at
                       FROM food_preparation p LEFT JOIN food_wastage w USING(preparation_id)
                       WHERE menu_id=?""", (menu_id,)).fetchone()


def submit_feedback(db, student_id, menu_id, rating, comments=None):
    from modules.password_manager import Denied
    raise Denied("Feedback requires an authenticated student and an active request.")


def get_feedback(db, menu_id):
    return db.execute("SELECT * FROM feedback WHERE menu_id=? ORDER BY feedback_id",
                      (menu_id,)).fetchall()


def average_rating(db, menu_id):
    return db.execute("SELECT AVG(rating) FROM feedback WHERE menu_id=?", (menu_id,)).fetchone()[0]
