import sqlite3 #DB 관련 함수 모음
from pathlib import Path #경로 관련된 파이썬 기본 라이브러리

def get_db(): #DB 연결 함수
    db_path = Path(__file__).resolve().parent / "qflow.db" #DB의 경로
    conn = sqlite3.connect(db_path) #이게 DB를 연결해주는 함수 conn이 DB랑 연결되었다
    return conn

def init_db():
    conn = get_db() #DB가 연결됨 sqlite3.connect(db_path)

    conn.execute("""
                    CREATE TABLE IF NOT EXISTS inspections (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        date TEXT,
                        product TEXT,
                        shift TEXT,
                        rebrazing INTEGER DEFAULT 0,
                        defect INTEGER DEFAULT 0,
                        good_qty INTEGER,
                        furnace TEXT
                    )
                """) #DB쿼리 sql 문을 날리는데 DB가 없으면 

    conn.commit() #저장 
    conn.close() #DB닫음

# 동일한 날짜, 제품, 근무조의 기존 검사 기록 개수를 조회하는 SQL
curl1 = """SELECT COUNT(*)
            FROM inspections
            WHERE date = ? AND product = ? AND shift = ?"""

# 검증된 검사 데이터를 inspections 테이블에 새 행으로 추가하는 SQL
curl2 = """INSERT INTO inspections
            (date, product, shift, rebrazing, defect, good_qty, furnace)
            VALUES (?, ?, ?, ?, ?, ?, ?)"""

# 전달받은 기록 ID와 일치하는 검사 기록을 조회하는 SQL
curl3 = "SELECT * FROM inspections WHERE id = ?"

# 검사 기록 전체 조회용 기본 SQL.
# WHERE 1=1은 날짜, 제품, 근무조 검색 조건을 AND로 추가하기 위한 기준이다.
curl4 = "SELECT * FROM inspections WHERE 1=1"

# ID에 해당하는 검사 기록의 재브레이징·불량·양품 수량과 호기를 수정한다.
curl5 = """UPDATE inspections
            SET rebrazing = ?, defect = ?,
                good_qty = ?, furnace = ?
            WHERE id = ?"""

# ID로 특정 검사 기록 한 건을 조회한다.
curl6 = "SELECT * FROM inspections WHERE id = ?"

# ID로 특정 검사 기록을 삭제한다.
curl7 = "DELETE FROM inspections WHERE id = ?"

# 제품별 기록 건수와 재브레이징·불량 합계를 집계한다.
curl8 = """
            SELECT product,
                   COUNT(*) AS record_count,
                   SUM(rebrazing) AS total_rebrazing,
                   SUM(defect) AS total_defect
            FROM inspections
            GROUP BY product
            ORDER BY product
        """

# 근무조별 기록 건수와 재브레이징·불량 합계를 집계한다.
curl9 = """
            SELECT shift,
                   COUNT(*) AS record_count,
                   SUM(rebrazing) AS total_rebrazing,
                   SUM(defect) AS total_defect
            FROM inspections
            GROUP BY shift
            ORDER BY shift
        """

# 날짜별 기록 건수와 재브레이징·불량 합계를 집계한다.
curl10 = """
            SELECT date,
                COUNT(*) AS record_count,
                SUM(rebrazing) AS total_rebrazing,
                SUM(defect) AS total_defect
            FROM inspections
            GROUP BY date
            ORDER BY date DESC
        """

# 검색 조건을 추가해 날짜·제품·근무조별 요약 통계를 조회한다.
curl11 = """
            SELECT date,
                product,
                shift,
                COUNT(*) AS record_count,
                SUM(rebrazing) AS total_rebrazing,
                SUM(defect) AS total_defect
            FROM inspections
            WHERE 1=1
        """

# CSV 다운로드에 사용할 조건별 요약 통계를 조회한다.
curl12 = """
            SELECT
                date,
                product,
                shift,
                COUNT(*) AS record_count,
                SUM(rebrazing) AS total_rebrazing,
                SUM(defect) AS total_defect
            FROM inspections
            WHERE 1=1
        """

# CSV 다운로드에 사용할 개별 검사 기록 7개 항목을 조회한다.
curl13 ="""
            SELECT date, product, shift,
                rebrazing, defect, good_qty, furnace
            FROM inspections
            WHERE 1=1
        """

# 선택한 날짜의 제품·근무조별 기록 수량과 양품 수량을 집계한다.
curl14 ="""
        SELECT
            product,
            shift,
            COUNT(*) AS record_count,
            SUM(rebrazing) AS total_rebrazing,
            SUM(defect) AS total_defect,
            SUM(good_qty) AS total_good_qty
        FROM inspections
        WHERE date = ?
        GROUP BY product, shift
        ORDER BY product, shift
        """

# 선택한 날짜의 호기별 양품 수량을 집계한다. 호기 정보가 없는 기록은 제외한다.
curl15 ="""
        SELECT
            product,
            shift,
            furnace,
            COUNT(*) AS record_count,
            SUM(good_qty) AS total_good_qty
        FROM inspections
        WHERE date = ?
          AND furnace IS NOT NULL
          AND TRIM(furnace) != ''
        GROUP BY product, shift, furnace
        ORDER BY product, shift, furnace
        """

# 지정한 날짜 범위의 일자별 기록 건수와 재브레이징·불량 합계를 조회한다.
curl16 ="""
        SELECT
            date,
            COUNT(*) AS record_count,
            COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
            COALESCE(SUM(defect), 0) AS total_defect
        FROM inspections
        WHERE date BETWEEN ? AND ?
        GROUP BY date
        ORDER BY date
        """

# 지정한 날짜·제품·근무조의 기록 건수와 재브레이징·불량 합계를 조회한다.
curl17 ="""
        SELECT
            COUNT(*) AS record_count,
            COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
            COALESCE(SUM(defect), 0) AS total_defect
        FROM inspections
        WHERE date = ? AND product = ? AND shift = ?
        """

# 지정한 날짜의 근무조별 기록 건수와 재브레이징·불량 합계를 조회한다.
curl18 ="""
        SELECT
            shift,
            COUNT(*) AS record_count,
            COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
            COALESCE(SUM(defect), 0) AS total_defect
        FROM inspections
        WHERE date = ?
        GROUP BY shift
        ORDER BY shift
        """

# 지정한 날짜의 제품별 기록 건수와 재브레이징·불량 합계를 조회한다.
curl19 ="""
        SELECT product,
                COUNT(*) AS record_count,
                COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                COALESCE(SUM(defect), 0) AS total_defect
        FROM inspections
        WHERE date = ?
        GROUP BY product
        ORDER BY product
        """

# 전체 기간의 제품별 기록 건수와 재브레이징·불량 합계를 조회한다.
curl20 ="""
        SELECT
            product,
            COUNT(*) AS record_count,
            COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
            COALESCE(SUM(defect), 0) AS total_defect
        FROM inspections
        GROUP BY product
        ORDER BY product
        """