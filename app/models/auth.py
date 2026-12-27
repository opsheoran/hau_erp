import hashlib
from app.db import DB
from app.models.audit import AuditModel


class AuthModel:
    @staticmethod
    def authenticate(username, password):
        """Authenticates user (supports Plain_text or SHA-1 password hash) and returns details including photo."""
        uname = (username or '').strip()
        pwd = str(password or '')
        if not uname or not pwd:
            return None
        pwd_sha1 = hashlib.sha1(pwd.encode('utf-8')).hexdigest()
        query = """
        SELECT U.*, R.rolename, E.fk_locid as DefaultLocID, E.empname, E.empcode, E.pk_empid,
        (SELECT TOP 1 filename FROM SAL_EmployeeDocument_Details WHERE fk_empid = E.pk_empid AND fk_doccatid = 1) as photo
        FROM UM_Users_Mst U
        LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
        LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
        WHERE U.loginname = ? AND U.active = 1
          AND (U.Plain_text = ? OR LOWER(ISNULL(U.password, '')) = LOWER(?))
        """
        user = DB.fetch_one(query, [uname, pwd, pwd_sha1])
        if user and user.get('photo'):
            photo_raw = str(user['photo'])
            if '/' in photo_raw:
                user['photo'] = photo_raw.split('/')[-1]
            elif ' ' in photo_raw and '.jpg' in photo_raw.lower():
                import re
                match = re.search(r'Photo\d+\.jpg', photo_raw, re.I)
                if match:
                    user['photo'] = match.group()
        return user

    @staticmethod
    def log_login(user_id, ip_address, user_agent='', loc_id=''):
        """Logs login into UM_UserLoginLog, Common_UserLoginTrack, and AuditTrial."""
        return AuditModel.record_login(user_id, ip_address, user_agent=user_agent, loc_id=loc_id)

    @staticmethod
    def log_logout(log_id, user_id=None, track_session_id=None, ip_address='', user_agent='', loc_id=''):
        """Logs logout into UM_UserLoginLog, Common_UserLoginTrack, and AuditTrial."""
        return AuditModel.record_logout(
            log_id, user_id=user_id, track_session_id=track_session_id,
            ip_addr=ip_address, user_agent=user_agent, loc_id=loc_id,
        )
