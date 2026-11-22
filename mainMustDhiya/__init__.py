"""
XAMPP MySQL / MariaDB 10.4+ Compatibility Layer for PT Mustdhiya Teknologi Indonesia (MDT).
Configures PyMySQL as MySQLdb and enables full compatibility with XAMPP MariaDB 10.4.32.
"""

try:
    import pymysql

    pymysql.version_info = (2, 2, 7, "final", 0)
    pymysql.install_as_MySQLdb()

    from django.db.backends.mysql.base import DatabaseWrapper
    from django.db.backends.mysql.features import DatabaseFeatures

    DatabaseWrapper.check_database_version_supported = lambda self: None
    DatabaseFeatures.minimum_database_version = property(lambda self: (10, 4) if self.connection.mysql_is_mariadb else (8, 0))
    DatabaseFeatures.can_return_columns_from_insert = False
    DatabaseFeatures.can_return_rows_from_bulk_insert = False
    DatabaseFeatures.has_native_uuid_field = False
except ImportError:
    pass
