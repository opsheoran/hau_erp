from app.db import DB
from datetime import datetime

class AuthModel:
    @staticmethod
    def authenticate(username, password):
        """Authenticates user and returns details including photo"""
        query = """
        SELECT U.*, R.rolename, E.fk_locid as DefaultLocID, E.empname, E.empcode, E.pk_empid,
        (SELECT TOP 1 filename FROM SAL_EmployeeDocument_Details WHERE fk_empid = E.pk_empid AND fk_doccatid = 1) as photo
        FROM UM_Users_Mst U
        LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
        LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
        WHERE U.loginname = ? AND U.Plain_text = ? AND U.active = 1
        """
        user = DB.fetch_one(query, [username, password])
        if user and user.get('photo'):
            # Clean filename: if it contains a slash, take only the part after the last slash
            photo_raw = str(user['photo'])
            if '/' in photo_raw:
                user['photo'] = photo_raw.split('/')[-1]
            elif ' ' in photo_raw and '.jpg' in photo_raw.lower():
                # Handle cases like "Dr OPS.jpgPhoto..." if they exist without slash
                import re
                match = re.search(r'Photo\d+\.jpg', photo_raw, re.I)
                if match:
                    user['photo'] = match.group()
        return user

    @staticmethod
    def log_login(user_id, ip_address):
        """Logs user login attempt; returns pk_ulogid so logout time can be stamped (live User Wise Log)."""
        query = "INSERT INTO UM_UserLoginLog (fk_userid, logintime, UserIP) VALUES (?, GETDATE(), ?)"
        DB.execute(query, [user_id, ip_address])
        try:
            return DB.fetch_scalar(
                "SELECT MAX(pk_ulogid) FROM UM_UserLoginLog WHERE fk_userid = ? AND logouttime IS NULL", [user_id]
            ) or None
        except Exception:
            return None

    @staticmethod
    def log_logout(log_id, user_id=None):
        """Stamp logouttime on the session's login row (falls back to the user's latest open row)."""
        try:
            if log_id:
                DB.execute("UPDATE UM_UserLoginLog SET logouttime = GETDATE() WHERE pk_ulogid = ? AND logouttime IS NULL", [log_id])
            elif user_id:
                DB.execute("""
                    UPDATE UM_UserLoginLog SET logouttime = GETDATE()
                    WHERE pk_ulogid = (SELECT MAX(pk_ulogid) FROM UM_UserLoginLog WHERE fk_userid = ? AND logouttime IS NULL)
                """, [user_id])
        except Exception:
            pass
