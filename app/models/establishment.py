from flask import session
from app.db import DB
from app.security import date_id_15, next_prefixed_id, safe_str


class EstablishmentModel:
    MASTER_TABLES = {
        'department': {'title': 'Department', 'table': 'Department_Mst', 'pk': 'pk_deptid', 'name': 'description', 'label': 'Department Name', 'pk_prefix': 'DP-', 'has_audit': True, 'max_len': 200},
        'designation': {'title': 'Designation', 'table': 'SAL_Designation_Mst', 'pk': 'pk_desgid', 'name': 'designation', 'label': 'Designation', 'pk_prefix': 'DS-', 'has_audit': True, 'max_len': 100},
        'district': {'title': 'District', 'table': 'distric_mst', 'pk': 'pk_districid', 'name': 'Description', 'label': 'District Name', 'is_identity': True, 'max_len': 20},
        'location': {'title': 'Location', 'table': 'Location_Mst', 'pk': 'pk_locid', 'name': 'locname', 'label': 'Location', 'pk_prefix': 'LO-', 'has_audit': True, 'max_len': 255},
        'ddo': {'title': 'DDO', 'table': 'DDO_Mst', 'pk': 'pk_ddoid', 'name': 'Description', 'label': 'DDO Description', 'pk_prefix': 'DD-', 'has_audit': True, 'max_len': 100},
        'section': {'title': 'Section', 'table': 'SAL_Section_Mst', 'pk': 'pk_sectionid', 'name': 'description', 'label': 'Section Description', 'pk_prefix': 'SE-', 'max_len': 100},
        'grade': {'title': 'Grade', 'table': 'SAL_Grade_Mst', 'pk': 'pk_gradeid', 'name': 'gradename', 'label': 'Grade Name', 'pk_prefix': 'GR-', 'has_audit': True, 'max_len': 150},
        'class': {'title': 'Class', 'table': 'SAL_Class_Mst', 'pk': 'pk_classid', 'name': 'classname', 'label': 'Class Name', 'pk_prefix': 'CL-', 'has_audit': True, 'max_len': 50},
        'religion': {'title': 'Religion Master', 'list_heading': 'List of Religions', 'table': 'Religion_Mst', 'pk': 'pk_religionid', 'name': 'religiontype', 'label': 'Religion', 'sno_header': 'S. No.', 'pk_prefix': 'RG-', 'has_audit': True, 'max_len': 50},
        'controlling_office': {'title': 'Controlling Office', 'list_heading': 'List of Controlling Offices', 'table': 'Sal_ControllingOffice_Mst', 'pk': 'pk_Controllid', 'name': 'description', 'label': 'Controlling Office', 'pk_prefix': 'CO-', 'has_audit': True, 'max_len': 100},
        'office_type': {'title': 'Office Type', 'list_heading': 'List of Office Types', 'table': 'OfficeTypeMaster', 'pk': 'officeTypeID', 'name': 'officename', 'label': 'Office Name', 'is_identity': True, 'max_len': 255},
        'city_category': {'title': 'City-Category Master', 'list_heading': 'List of City Categories', 'table': 'SAL_CityCategory_Mst', 'pk': 'pk_ccid', 'name': 'citycategory', 'label': 'City-Category', 'sno_header': 'S. No.', 'pk_prefix': 'CC-', 'has_audit': True, 'max_len': 10},
        'city': {'title': 'City', 'list_heading': 'List of Cities', 'table': 'SAL_City_Mst', 'pk': 'pk_cityid', 'name': 'cityname', 'label': 'City Name', 'pk_prefix': 'CT-', 'has_audit': True, 'max_len': 50},
        'salutation': {'title': 'Salutation Master', 'list_heading': 'List of Salutations', 'table': 'SAL_Salutation_Mst', 'pk': 'PK_Salutation_ID', 'name': 'Salutation_Name', 'label': 'Salutation Name', 'sno_header': 'S.No.', 'has_remarks': True, 'remarks_col': 'Remarks', 'is_identity': True, 'max_len': 15},
        'relation': {'title': 'Relation', 'list_heading': 'List of Relations', 'table': 'Relation_MST', 'pk': 'Pk_Relid', 'name': 'Relation_name', 'label': 'Relation Name', 'is_identity': True, 'max_len': 50},
        'category': {'title': 'Category', 'list_heading': 'List of Categories', 'table': 'SAL_Category_Mst', 'pk': 'pk_catid', 'name': 'category', 'label': 'Category', 'pk_prefix': 'CA-', 'has_audit': True, 'max_len': 50},
        'gad_nongad': {'title': 'Gad-Nongad Master', 'list_heading': 'List of Gad-Nongad Details', 'table': 'SAL_GadNongad_Mst', 'pk': 'pk_gadid', 'name': 'gadnongad', 'label': 'Gad-Nongad Description', 'sno_header': 'S. No.', 'pk_prefix': 'GN-', 'has_audit': True, 'max_len': 50},
        'discipline': {'title': 'Discipline Master', 'list_heading': 'List of Disciplines', 'table': 'SAL_Discipline_Mst', 'pk': 'pk_disid', 'name': 'discipline', 'label': 'Discipline Name', 'sno_header': 'S. No.', 'pk_prefix': 'DS-', 'has_audit': True, 'max_len': 100},
    }

    @staticmethod
    def get_record(key, rid):
        cfg = EstablishmentModel.MASTER_TABLES.get(key)
        if not cfg:
            return None
        return DB.fetch_one(f"SELECT * FROM {cfg['table']} WHERE {cfg['pk']} = ?", [rid])

    @staticmethod
    def save_record(key, data, user_id=None):
        cfg = EstablishmentModel.MASTER_TABLES.get(key)
        if not cfg:
            return False
        pk, table, name_col = cfg['pk'], cfg['table'], cfg['name']
        max_len = cfg.get('max_len', 100)
        val = safe_str(data.get(name_col) or data.get('name'), max_len)
        if not val:
            return False
        edit_id = (data.get('pk_id') or data.get(pk) or '').strip()
        uid = safe_str(user_id or session.get('user_id') or 'ES-2167', 15)
        dt_id = date_id_15()
        has_remarks = cfg.get('has_remarks', False)
        remarks_col = cfg.get('remarks_col', 'Remarks')
        remarks_val = safe_str(data.get(remarks_col) or data.get('remarks'), 500) if has_remarks else None

        existing = EstablishmentModel.get_record(key, edit_id) if edit_id else None
        if existing:
            if has_remarks:
                return DB.execute(
                    f"UPDATE {table} SET {name_col} = ?, {remarks_col} = ? WHERE {pk} = ?",
                    [val, remarks_val, edit_id],
                )
            if cfg.get('has_audit'):
                return DB.execute(
                    f"UPDATE {table} SET {name_col} = ?, fk_updUserID = ?, fk_updDateID = ? WHERE {pk} = ?",
                    [val, uid, dt_id, edit_id],
                )
            return DB.execute(f"UPDATE {table} SET {name_col} = ? WHERE {pk} = ?", [val, edit_id])

        if cfg.get('is_identity'):
            if has_remarks:
                return DB.execute(
                    f"INSERT INTO {table} ({name_col}, {remarks_col}) VALUES (?, ?)",
                    [val, remarks_val],
                )
            return DB.execute(f"INSERT INTO {table} ({name_col}) VALUES (?)", [val])

        new_id = edit_id if edit_id else next_prefixed_id(table, pk, cfg.get('pk_prefix', 'ES-'))
        if cfg.get('has_audit'):
            return DB.execute(
                f"INSERT INTO {table} ({pk}, {name_col}, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) "
                f"VALUES (?, ?, ?, ?, ?, ?)",
                [new_id, val, uid, uid, dt_id, dt_id],
            )
        return DB.execute(f"INSERT INTO {table} ({pk}, {name_col}) VALUES (?, ?)", [new_id, val])

    @staticmethod
    def delete_record(key, rid):
        cfg = EstablishmentModel.MASTER_TABLES.get(key)
        if not cfg:
            return False
        return DB.execute(f"DELETE FROM {cfg['table']} WHERE {cfg['pk']} = ?", [rid])
