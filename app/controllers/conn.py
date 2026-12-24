from flask import request, render_template, url_for
from flask import redirect, Response
from datetime import date, date as date_type
from pathlib import Path
import sqlite3
import csv
import io
import os
import re
from openai import OpenAI
from models import data
from app_instance import app  #flask 객체

# 검사 기록 등록에 허용되는 데품명과 근무조 목록
ALLOWED_PRODUCTS = (
    "감마2 350bar",
    "감마2 350bar SULEV",
    "LPDI",
    "감마2 350bar 유로-7",
    "KAPPA 1.6 250bar",
    "KAPPA 1.4 200bar",
    "KAPPA 1.4 250bar",
    "K-유로",
    "K-슬리브"
)

ALLOWED_SHIFTS = ("A조", "B조", "C조") # 허용 근무조 목록(튜플)

# GET 요청은 등록 화면 표시,  POST 요청은 입력값 검증 후 DB에 검사 기록 저장
@app.route("/", methods=["GET", "POST"]) #라우터가 여기 다 모여 있음 여기서 웹주소 지정
def home():
    if request.method == "POST": #
        date = request.form.get("date") #날짜 관련 변수
        product = request.form.get("product") #제품 
        shift = request.form.get("shift") #근무조

        if not date or not product:
            return "검사 날짜와 제품명을 입력해 주세요.", 400  
        try:
            date_type.fromisoformat(date)
        except ValueError:
            return "올바른 검사 날짜를 입력해 주세요.", 400

        # 화면에서 선택한 값이라도 서버에서 허용 제품인지 다시 검증한다.
        if product not in ALLOWED_PRODUCTS:
            return "등록되지 않은 제품명입니다.", 400

        if shift not in ALLOWED_SHIFTS:
            return "근무조를 A조, B조, C조 중에서 선택해 주세요.", 400

        # 폼에서 수량을 가져와 정수 변환을 시도한다. 변환할 수 없으면 None을 반환한다.
        rebrazing = request.form.get("rebrazing", type=int)
        defect = request.form.get("defect", type=int) # HTML 폼에서 불량 수량을 가져와 정수로 변환한다. 변환 실패 시 None 반환

        if rebrazing is None or defect is None or rebrazing < 0 or defect < 0:
            return "재브레이징과 불량 수량은 0 이상의 정수로 입력해 주세요.", 400

        # K제품에 필요한 양품 수량과 로 호기를 폼에서 가져온다.
        good_qty = request.form.get("good_qty", type=int)
        furnace = request.form.get("furnace")

        # K제품은 양품 수량과 GDI 브레이징 로 호기(3~6)를 검증한다.
        if product in ("K-유로", "K-슬리브"):
            if good_qty is None or good_qty < 0 or furnace not in ("3", "4", "5", "6"):
                return "K제품은 양품 수량과 로 호기를 올바르게 입력해 주세요.", 400
        else:
            # K제품이 아니면 두 값을 저장 대상에서 제외한다.
            good_qty = None
            furnace = None

        # data.py의 get_db()를 호출해 DB 연결 객체를 가져온다.
        conn = data.get_db()

        # 같은 날짜, 제품, 근무조로 이미 등록된 검사 기록의 개수를 조회한다.
        # 조회 결과는 등록 후 기존 기록 안내에 활용된다.
        existing_count = conn.execute(
            data.curl1,
            (date, product, shift)
        ).fetchone()[0]

        # data.py의 curl2를 실행해 검사 기록 추가
        cursor = conn.execute(
            data.curl2,
            (date, product, shift, rebrazing, defect, good_qty, furnace)
        )

        # INSERT로 생성된 기록 ID를 가져오고 변경사항을 확정한다.
        record_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return redirect(
            url_for(
                "success", #여기서 success 페이지로 넘어가고 
                record_id=record_id, #success 페이지의 record_id가 정의되고 
                existing_count=existing_count
            )
        )


    selected_product = request.args.get("product", "")
    selected_shift = request.args.get("shift", "")
    return render_template("home.html",
                           selected_product=selected_product,
                           selected_shift=selected_shift,
                           products=ALLOWED_PRODUCTS,
                           shifts=ALLOWED_SHIFTS
    )

# URL 경로의 record_id를 정수로 받아 성공 페이지 요청을 처리한다.
@app.route("/success/<int:record_id>") #
def success(record_id):
    # URL 쿼리에서 기존 기록 개수를 가져온다.
    existing_count = request.args.get("existing_count", default=0, type=int)

    # DB에 연결하고 조회 결과를 컬럼명으로도 접근할 수 있게 설정한다.
    conn = data.get_db()
    conn.row_factory = sqlite3.Row

    # 전달받은 record_id에 해당하는 검사 기록 한 행을 조회한다.
    row = conn.execute(
        data.curl3,
        (record_id,)
    ).fetchone()
    conn.close()

    # 해당 ID의 검사 기록이 없으면 404 응답을 반환한다.
    if row is None:
        return "해당 검사 기록을 찾을 수 없습니다.", 404

    # 조회한 검사 기록과 기존 기록 개수를 success.html에 전달해 성공 화면을 생성한다.
    return render_template(
        "success.html",
        date=row["date"],
        product=row["product"],
        shift=row["shift"],
        rebrazing=row["rebrazing"],
        defect=row["defect"],
        good_qty=row["good_qty"],
        furnace=row["furnace"],
        existing_count = existing_count
    )


# 검사 기록 목록 조회 및 검색 요청을 처리한다.
@app.route("/records")
def records():

    # URL의 검색 조건에서 날짜, 제품명, 근무조를 가져온다.
    search_date = request.args.get("date")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    conn = data.get_db()

    # data.py에 정의된 기본 조회 SQL과 검색 조건을 담을 리스트 준비
    sql = data.curl4 #"SELECT * FROM inspections WHERE 1=1"
    params = []

    # 날짜를 입력했다면 해당 날짜와 일치하는 기록만 조회
    if search_date:
        sql += " AND date = ?" # sql ="SELECT * FROM inspections WHERE 1=1 AND date = ?"
        #쿼리 문자열을 연산해서 쿼리를 원하는 용도로 바꿔서 사용한다
        params.append(search_date)

    # 제품명을 입력했다면 해당 문자열을 포함하는 제품 검색
    if search_product:
        sql += " AND product LIKE ?"
        params.append("%" + search_product + "%")

    # 근무조를 입력했다면 해당 근무조의 기록만 조회
    if search_shift:
        sql += " AND shift = ?"
        params.append(search_shift)

    # 완성된 SQL과 검색 조건을 실행해 검사 기록 전체 가져오기
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    # 조회 결과와 검색 조건을 records.html애 전달
    return render_template("records.html", rows=rows,
     search_date=search_date,
     search_product=search_product,
     search_shift=search_shift
)

# 기록 ID를 받아 수정 화면(GET)과 수정 요청(POST)을 처리한다.
@app.route("/edit/<int:record_id>", methods=["GET", "POST"])
def edit_record(record_id):
    conn = data.get_db()

    # POST 요청이면 사용자가 수정한 검사 수량과 로 호기를 가져온다.
    if request.method == "POST":
        rebrazing = request.form.get("rebrazing", type=int)
        defect = request.form.get("defect", type=int)
        good_qty = request.form.get("good_qty", type=int)
        furnace = request.form.get("furnace")

        # 재브레이징과 불량 수량은 0 이상의 정수만 허용한다.
        if rebrazing is None or defect is None or rebrazing < 0 or defect < 0:
            conn.close()
            return "수량은 0 이상의 정수로 입력해 주세요.", 400

        # 양품 수량이 입력된 경우 음수는 허용되지 않는다.
        if good_qty is not None and good_qty < 0:
            conn.close()
            return "양품 수량은 0 이상의 정수로 입력해 주세요.", 400

        # 로 호기가 입력된 경우 3~6호기만 허용한다.
        if furnace is not None and furnace not in ("3", "4", "5", "6"):
            conn.close()
            return "로 호기는 3~6호기 중에서 선택해 주세요.", 400

        # 해당 ID의 제품명을 조회해 K제품인지 확인한다.
        product_row = conn.execute(
            "SELECT product FROM inspections WHERE id = ?",
            (record_id,)
        ).fetchone()

        # 수정할 기록이 없다면 404 응답을 반환한다.
        if product_row is None:
            conn.close()
            return "해당 검사 기록이 없습니다.", 404

        # K제품은 양품 수량과 3~6호기 입력이 필수다.
        if product_row[0] in ("K-유로", "K-슬리브"):
            if good_qty is None or furnace not in ("3", "4", "5", "6"):
                conn.close()
                return "K제품은 양품 수량과 로 호기를 반드시 입력해 주세요.", 400
        else:
            # K제품이 아니면 양품 수량과 로 호기를 저장하지 않는다.
            good_qty = None
            furnace = None

        # 검증한 값으로 해당 검사 기록의 수량과 로 호기를 수정한다.
        cursor = conn.execute(
            data.curl5,
            (rebrazing, defect, good_qty, furnace, record_id)
        )

        # 수정 대상 행이 없다면 404 응답을 반환한다.
        if cursor.rowcount == 0:
            conn.close()
            return "해당 검사 기록이 없습니다.", 404

        # DB 변경사항을 확정하고 검사 목록으로 이동한다.
        conn.commit()
        conn.close()

        return redirect("/records")

    # GET 요청에서는 기존 기록을 조회해 수정 화면에 전달한다.
    row = conn.execute(
        data.curl6,
        (record_id,)
    ).fetchone()
    conn.close()

    if row is None:
        return "해당 검사 기록이 없습니다.", 404

    return render_template("edit.html", row=row)

# 검사 기록 ID를 받아 해당 기록을 삭제한다. POST 요청만 허용한다.
@app.route("/delete/<int:record_id>", methods=["POST"])
def delete_record(record_id):
    # 데이터베이스 연결
    conn = data.get_db()

    # 전달받은 ID에 해당하는 검사 기록 삭제 SQL 실행
    cursor = conn.execute(
        data.curl7,
        (record_id,)
    )

    # 삭제된 기록이 없으면 404 오류 반환
    if cursor.rowcount == 0:
        conn.close()
        return "해당 검사 기록이 없습니다.", 404

    # 삭제 내용을 DB에 확정하고 연결 종료
    conn.commit()
    conn.close()

    # 삭제 후 검사 기록 목록으로 이동
    return redirect("/records")

# 검사 기록을 제품, 근무조, 날짜별로 집계해 대시보드에 제공한다.
@app.route("/dashboard")
def dashboard():
    # URL에서 대시보드 검색 조건 가져오기
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    # 데이터베이스 연결
    conn = data.get_db()

    # 제품별 통계 조회
    product_stats = conn.execute(data.curl8).fetchall()

    # 근무조별 통계 조회
    shift_stats = conn.execute(data.curl9).fetchall()


    # 날짜별 통계 조회
    date_stats = conn.execute(data.curl10).fetchall()

    # 조건별 요약 통계 SQL과 검색값 리스트 준비
    summary_sql = data.curl11
    summary_params = []

    # 날짜 조건 추가
    if search_date:
        summary_sql += " AND date = ?"
        summary_params.append(search_date)

    # 제품명 포함 검색 조건 추가
    if search_product:
            summary_sql += " AND product LIKE ?"
            summary_params.append("%" + search_product + "%")

    # 근무조 조건 추가
    if search_shift:
            summary_sql += " AND shift = ?"
            summary_params.append(search_shift)

    # 날짜, 제품, 근무조별로 묶고 최신 날짜부터 정렬
    summary_sql += """
        GROUP BY date, product, shift
        ORDER BY date DESC, product, shift
    """

    # 검색 조건을 적용한 요약 통계 조회
    daily_summary = conn.execute(
        summary_sql, summary_params
    ).fetchall()

    # 데이터베이스 연결 종료
    conn.close()

    # 조회한 통계 결과와 검색 조건을 대시보드 HTML에 전달한다.
    return render_template(
        "dashboard.html",
        product_stats=product_stats,
        shift_stats=shift_stats,
        date_stats=date_stats,
        daily_summary=daily_summary,
        search_date=search_date,
        search_product=search_product,
        search_shift=search_shift
    )

# 검색 조건에 맞는 요약 통계를 CSV 파일로 다운로드한다.
@app.route("/download_csv")
def download_csv():
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    # 메모리에서 CSV 데이터를 만들고 작성 도구를 준비한다.
    output = io.StringIO()
    writer = csv.writer(output)

    # CSV 파일의 첫 번째 줄에 컬럼 제목을 작성한다.
    writer.writerow([
        "검사 날짜",
        "제품명",
        "근무조",
        "기록 건수",
        "재브레이징 합계",
        "불량 합계"
    ])

    conn = data.get_db()

    # 검색 조건을 적용해 요약 통계 조회 SQL을 구성한다.
    summary_sql = data.curl12
    summary_params = []

    if search_date:
        summary_sql += " AND date = ?"
        summary_params.append(search_date)

    if search_product:
        summary_sql += " AND product LIKE ?"
        summary_params.append("%" + search_product + "%")

    if search_shift:
        summary_sql += " AND shift = ?"
        summary_params.append(search_shift)

    summary_sql += """
        GROUP BY date, product, shift
        ORDER BY date DESC, product, shift
    """

    rows = conn.execute(summary_sql, summary_params).fetchall()

    conn.close()

    # SQL 조회 결과를 CSV의 각 행에 작성한다.
    for row in rows:
        writer.writerow([
            row[0],
            row[1],
            row[2],
            row[3],
            row[4],
            row[5]
        ])

    # UTF-8 BOM을 추가해 엑셀에서 한글이 깨지는 문제를 줄인다.
    csv_data = "\ufeff" + output.getvalue()

    # 작성한 CSV 데이터를 다운로드 응답으로 전달한다.
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=qflow_test.csv"
        }
    )

# 검색 조건에 맞는 개별 검사 기록을 CSV 파일로 다운로드한다.
@app.route("/download_records_csv")
def download_records_csv():
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    conn = data.get_db()

    # 개별 기록 조회 SQL과 검색값 리스트를 준비한다.
    sql = data.curl13 
    params = []

    if search_date:
        sql += " AND date = ?"
        params.append(search_date)

    if search_product:
        sql += " AND product LIKE ?"
        params.append("%" + search_product + "%")

    if search_shift:
        sql += " AND shift = ?"
        params.append(search_shift)

    # 날짜 내림차순, 같은 날짜에서는 최신 ID순으로 정렬한다.
    sql += " ORDER BY date DESC, id DESC"

    rows = conn.execute(sql, params).fetchall()

    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "검사 날짜",
        "제품명",
        "근무조",
        "재브레이징 수량",
        "불량 수량",
        "양품 수량",
        "로 호기"
    ])

    # 조회된 기록을 CSV에 작성하고 NULL 값은 빈칸으로 처리한다.
    for row in rows:
        writer.writerow([
            value if value is not None else ""
            for value in row
        ])

    csv_data = "\ufeff" + output.getvalue()

    # CSV 데이터를 다운로드 응답으로 반환한다.
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
                "attachment; filename=qflow_records.csv"
        }
    )

# 선택한 날짜의 검사 기록과 호기별 기록을 일보 화면에 표시한다.
@app.route("/daily-report")
def daily_report():
    # 날짜가 지정되지 않았다면 오늘 날짜를 사용한다.
    selected_date = request.args.get("date") or date.today().isoformat()

    # 날짜 형식을 확인하고 잘못된 날짜라면 오늘 날짜로 변경한다.
    try:
        date.fromisoformat(selected_date)
    except ValueError:
        selected_date = date.today().isoformat()

    conn = data.get_db()

    # 선택한 날짜의 검사 기록을 조회한다.
    records = conn.execute(
        data.curl14,
        (selected_date,)
    ).fetchall()

    # 선택한 날짜의 호기별 검사 기록을 조회한다.
    furnace_records = conn.execute(
        data.curl15,
        (selected_date,)
    ).fetchall()

    conn.close()

    # 조회한 기록과 출력 날짜를 일보 HTML에 전달한다.
    return render_template(
        "daily_report.html",
        selected_date=selected_date,
        print_date=date.today().isoformat(),
        records=records,
        furnace_records=furnace_records
    )

# AI 채팅 화면에서 사용자의 질문을 받아 처리한다.
@app.route("/ai-chat")
def ai_chat():
    # URL에서 질문을 가져오고 답변 변수를 초기화한다.
    question = request.args.get("question", "").strip()
    answer = ""

    # 질문에 브레이징 관련 키워드가 있으면 현장 지식 파일의 내용을 가져온다.
    def search_knowledge(question):
        guide_path = (
                Path(__file__).resolve().parent
                / "knowledge"
                / "brazing_guide.txt"
        )

        if not guide_path.exists():
            return ""

        content = guide_path.read_text(encoding="utf-8")

        keywords = (
            "브레이징", "용가제", "접합", "컵",
            "홀더", "파이프", "검사", "재브레이징"
        )

        if any(word in question for word in keywords):
            return content

        return ""

    # 지정한 날짜 범위의 검사 기록을 날짜별로 집계한다.
    def get_date_trend_summary(start_date, end_date):
        conn = data.get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(data.curl16,
                (start_date, end_date)
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return f"{start_date}부터 {end_date}까지 등록된 검사 기록이 없습니다."

        # 조회 결과를 날짜별 설명 문장으로 변환한다.
        lines = [f"[{start_date} ~ {end_date} 날짜별 검사 기록]"]

        for row in rows:
            lines.append(
                f"날짜: {row['date']}, "
                f"기록 건수: {row['record_count']}, "
                f"재브레이징: {row['total_rebrazing']}건, "
                f"불량: {row['total_defect']}건"
            )

        return "\n".join(lines)

    # # 특정 날짜·제품·근무조의 검사 기록을 요약해 문자열로 반환한다.
    def get_product_shift_summary(selected_date, product, shift):
        conn = data.get_db()
        conn.row_factory = sqlite3.Row

        try:
            row = conn.execute(data.curl17,
                (selected_date, product, shift)
            ).fetchone()
        finally:
            conn.close()

        if row["record_count"] == 0:
            return f"{selected_date} {shift} {product}의 등록된 검사 기록이 없습니다."

        return (
            f"[{selected_date} {shift} {product} 검사 기록]\n"
            f"기록 건수: {row['record_count']}\n"
            f"재브레이징: {row['total_rebrazing']}건\n"
            f"불량: {row['total_defect']}건"
        )

    # 특정 날짜의 근무조별 검사 기록을 집계하고 요약 문장으로 반환한다.
    def get_shift_inspection_summary(selected_date):
        conn = data.get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(data.curl18,
                (selected_date,)
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return f"{selected_date}에는 등록된 검사 기록이 없습니다."

        lines = [f"[{selected_date} 근무조별 검사 기록]"]

        for row in rows:
            lines.append(
                f"근무조: {row['shift']}, "
                f"기록 건수: {row['record_count']}, "
                f"재브레이징: {row['total_rebrazing']}건, "
                f"불량: {row['total_defect']}건"
            )

        return "\n".join(lines)

    # 특정 날짜의 제품별 검사 기록을 집계하고 요약 문장으로 반환한다.
    def get_daily_inspection_summary(selected_date):
        conn = data.get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(data.curl19,
                (selected_date,)
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return f"{selected_date}에는 등록된 검사 기록이 없습니다."

        lines = [f"[{selected_date} 검사 기록]"]

        for row in rows:
            lines.append(
                f"제품: {row['product']}, "
                f"기록 건수: {row['record_count']}, "
                f"재브레이징: {row['total_rebrazing']}건, "
                f"불량: {row['total_defect']}건"
            )

        return "\n".join(lines)

    # 전체 기간의 제품별 검사 기록을 집계하고 요약 문장으로 반환한다.
    def get_inspection_summary():
        conn = data.get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(data.curl20).fetchall()
        finally:
            conn.close()

        if not rows:
            return "등록된 검사 기록이 없습니다."

        lines = ["[Q-Flow 실제 검사 기록 요약]"]

        for row in rows:
            lines.append(
                f"제품: {row['product']}, "
                f"기록 건수: {row['record_count']}, "
                f"재브레이징: {row['total_rebrazing']}건, "
                f"불량: {row['total_defect']}건"
            )

        return "\n".join(lines)

    # 사용자 질문을 분석하고 검사 통계와 현장 지식을 결합해 AI 답변을 준비한다.
    def ask_llm(question):
        # OpenAI API 호출에 사용할 클라이언트를 생성한다.
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

        # 질문에서 현장 지식을 찾고 날짜 형식을 분석한다.
        knowledge = search_knowledge(question)
        date_matches = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", question)
        date_match = re.search(
            r"(?<!\d)(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일(?!\d)|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)",
            question
        )

        # 질문에 날짜가 두 개 이상 있으면 날짜 범위 통계를 조회한다.
        if len(date_matches) >= 2:
            start_date = date_matches[0]
            end_date = date_matches[1]

            try:
                date_type.fromisoformat(start_date)
                date_type.fromisoformat(end_date)

                if start_date > end_date:
                    inspection_summary = "시작 날짜가 종료 날짜보다 늦습니다."
                else:
                    inspection_summary = get_date_trend_summary(
                        start_date, end_date
                    )
            except ValueError:
                inspection_summary = "질문에 입력된 날짜가 올바르지 않습니다."

        # 날짜가 하나라면 제품명과 근무조를 찾아 적절한 통계를 조회한다.
        elif date_match:
            if date_match.group(1):
                selected_date = (
                    f"{int(date_match.group(1)):04d}-"
                    f"{int(date_match.group(2)):02d}-"
                    f"{int(date_match.group(3)):02d}"
                )
            # 질문에 날짜가 없으면 전체 기간의 제품별 통계를 조회한다.
            else:
                selected_date = date_match.group()
            try:
                date_type.fromisoformat(selected_date)
                matched_product = next(
                    (product for product in sorted(ALLOWED_PRODUCTS, key=len, reverse=True)
                     if product in question),
                    None
                )

                matched_shift = next(
                    (shift for shift in ("A조", "B조", "C조") if shift in question),
                    None
                )

                if matched_product and matched_shift:
                    inspection_summary = get_product_shift_summary(
                        selected_date, matched_product, matched_shift
                    )
                elif matched_shift or "근무조" in question:
                    inspection_summary = get_shift_inspection_summary(selected_date)
                else:
                    inspection_summary = get_daily_inspection_summary(selected_date)
            except ValueError:
                inspection_summary = "질문에 입력된 날짜가 올바르지 않습니다."
        else:
            inspection_summary = get_inspection_summary()

        # 현장 참고 지식과 실제 검사 통계를 하나의 문자열로 결합한다.
        knowledge = f"{knowledge}\n\n{inspection_summary}"

        # AI가 참고 자료를 근거로 답변하도록 프롬프트를 구성한다.
        if knowledge:
            prompt = (
                f"다음은 Q-Flow의 검사 참고 자료입니다.\n\n"
                f"{knowledge}\n\n"
                f"사용자 질문: {question}\n\n"
                "참고 자료에 근거하여 답변하고, "
                "자료에 없는 내용은 추측하지 마세요. "
                "참고 자료는 공식 작업표준서가 아닌 "
                "개인 경험 기반 예시 자료입니다."
            )
        else:
            prompt = question

        # 검사 통계와 현장 지식을 포함한 질문을 OpenAI API에 전달한다.
        response = client.responses.create(
            model="gpt-4.1-mini",
            instructions=(
                "당신은 자동차 연료파이프 제조 공정의 품질관리 보조 AI입니다. "
                "한국어로 쉽고 정확하게 답변하세요. "
                "브레이징 공정에서는 '납땜'보다 '용가제', "
                "'용융 부족', '접합 불량', '재브레이징' 등의 현장 용어를 사용하세요. "
                "검사 기준이나 수치를 임의로 만들어내지 마세요. "
                "실제 검사 기록이 제공되지 않았다면 알 수 없다고 답하세요. "
                "답변은 일반 텍스트로 작성하고 Markdown 기호(**, ## 등)는 사용하지 마세요."
                "검사 기록 건수는 데이터베이스에 저장된 행의 수이며, 검사 제품 수량이 아닙니다. "
                "재브레이징이나 불량 수량이 0이어도 전체 제품이 양품이라고 단정하지 마세요. "
                "기록에 없는 불량 발생 원인이나 검사 결과를 추측하지 마세요. "
                "재브레이징 수량은 기록된 발생 수량이며, 실제 재작업 횟수와 동일하다고 단정하지 마세요. "
                "제품별 발생 수량만으로 용가제 용융 부족이나 접합 불량 등 구체적인 원인을 판단하지 마세요. "
            ),
            input=prompt,
            max_output_tokens=400
        )
        
        # AI가 생성한 답변 텍스트를 호출한 곳으로 반환한다.
        return response.output_text

    # 질문이 입력된 경우 내용에 따라 직접 DB 조회 또는 AI 호출을 수행한다.
    if question:
        # 오늘 재브레이징 수량을 묻는 질문은 DB에서 직접 합계를 계산한다.
        if "오늘" in question and "재브레이징" in question:
            today = date_type.today().isoformat()

            conn = data.get_db()
            result = conn.execute(
                """
                SELECT COALESCE(SUM(rebrazing), 0)
                FROM inspections
                WHERE date = ?
                """,
                (today,)
            ).fetchone()
            conn.close()

            total = result[0]
            answer = f"{today} 기준 재브레이징 수량은 총 {total}건입니다."

        # 오늘 불량 수량을 묻는 질문도 DB에서 직접 합계를 계산한다.
        elif "오늘" in question and "불량" in question:
            today = date_type.today().isoformat()

            conn = data.get_db()
            result = conn.execute(
                """
                SELECT COALESCE(SUM(defect), 0)
                FROM inspections
                WHERE date = ?
                """,
                (today,)
            ).fetchone()
            conn.close()

            total = result[0]
            answer = f"{today} 기준 불량 수량은 총 {total}건입니다."

        # 그 외 질문은 AI 함수로 처리하고 오류 발생 시 안내 문구를 표시한다.
        else:
            try:
                answer = ask_llm(question)



            except Exception:
                app.logger.exception("LLM 호출 실패")
                answer = "AI 답변을 가져오지 못했습니다. API 설정과 연결 상태를 확인해 주세요."

    # 사용자 질문과 최종 답변을 AI 채팅 화면에 전달한다.
    return render_template(
        "ai_chat.html",
        question=question,
        answer=answer
    )
