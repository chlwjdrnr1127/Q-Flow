from flask import Flask, request, render_template_string, render_template, url_for
from flask import redirect, Response
from datetime import date, date as date_type
from pathlib import Path
import sqlite3
import csv
import io
import os
import re
from openai import OpenAI

app = Flask(__name__)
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
ALLOWED_SHIFTS = ("A조", "B조", "C조")

def get_db():
    db_path = Path(__file__).resolve().parent / "qflow.db"
    conn = sqlite3.connect(db_path)
    return conn

def init_db():
    conn = get_db()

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
    """)

    conn.commit()
    conn.close()

@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "POST":
        date = request.form.get("date")
        product = request.form.get("product")
        shift = request.form.get("shift")

        if not date or not product:
            return "검사 날짜와 제품명을 입력해 주세요.", 400
        try:
            date_type.fromisoformat(date)
        except ValueError:
            return "올바른 검사 날짜를 입력해 주세요.", 400

        if product not in ALLOWED_PRODUCTS:
            return "등록되지 않은 제품명입니다.", 400

        if shift not in ALLOWED_SHIFTS:
            return "근무조를 A조, B조, C조 중에서 선택해 주세요.", 400

        rebrazing = request.form.get("rebrazing", type=int)
        defect = request.form.get("defect", type=int)

        if rebrazing is None or defect is None or rebrazing < 0 or defect < 0:
            return "재브레이징과 불량 수량은 0 이상의 정수로 입력해 주세요.", 400

        good_qty = request.form.get("good_qty", type=int)
        furnace = request.form.get("furnace")

        if product in ("K-유로", "K-슬리브"):
            if good_qty is None or good_qty < 0 or furnace not in ("3", "4", "5", "6"):
                return "K제품은 양품 수량과 로 호기를 올바르게 입력해 주세요.", 400
        else:
            good_qty = None
            furnace = None

        conn = get_db()
        existing_count = conn.execute(
            """SELECT COUNT(*)
               FROM inspections
               WHERE date = ? AND product = ? AND shift = ?""",
            (date, product, shift)
        ).fetchone()[0]
        cursor = conn.execute(
            """INSERT INTO inspections
            (date, product, shift, rebrazing, defect, good_qty, furnace)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (date, product, shift, rebrazing, defect, good_qty, furnace)
        )
        record_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return redirect(
            url_for(
                "success",
                record_id=record_id,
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
@app.route("/success/<int:record_id>")
def success(record_id):
    existing_count = request.args.get("existing_count", default=0, type=int)

    conn = get_db()
    conn.row_factory = sqlite3.Row

    row = conn.execute(
        "SELECT * FROM inspections WHERE id = ?",
        (record_id,)
    ).fetchone()
    conn.close()

    if row is None:
        return "해당 검사 기록을 찾을 수 없습니다.", 404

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

@app.route("/records")
def records():
    search_date = request.args.get("date")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    conn = get_db()

    sql = "SELECT * FROM inspections WHERE 1=1"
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

    rows = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template("records.html", rows=rows,
     search_date=search_date,
     search_product=search_product,
     search_shift=search_shift
)

@app.route("/edit/<int:record_id>", methods=["GET", "POST"])
def edit_record(record_id):
    conn = get_db()

    if request.method == "POST":
        rebrazing = request.form.get("rebrazing", type=int)
        defect = request.form.get("defect", type=int)

        good_qty = request.form.get("good_qty", type=int)
        furnace = request.form.get("furnace")

        if rebrazing is None or defect is None or rebrazing < 0 or defect < 0:
            conn.close()
            return "수량은 0 이상의 정수로 입력해 주세요.", 400

        if good_qty is not None and good_qty < 0:
            conn.close()
            return "양품 수량은 0 이상의 정수로 입력해 주세요.", 400

        if furnace is not None and furnace not in ("3", "4", "5", "6"):
            conn.close()
            return "로 호기는 3~6호기 중에서 선택해 주세요.", 400

        product_row = conn.execute(
            "SELECT product FROM inspections WHERE id = ?",
            (record_id,)
        ).fetchone()

        if product_row is None:
            conn.close()
            return "해당 검사 기록이 없습니다.", 404

        if product_row[0] in ("K-유로", "K-슬리브"):
            if good_qty is None or furnace not in ("3", "4", "5", "6"):
                conn.close()
                return "K제품은 양품 수량과 로 호기를 반드시 입력해 주세요.", 400
        else:
            good_qty = None
            furnace = None

        cursor = conn.execute(
            """UPDATE inspections
            SET rebrazing = ?, defect = ?,
                good_qty = ?, furnace = ?
            WHERE id = ?""",
            (rebrazing, defect, good_qty, furnace, record_id)
        )

        if cursor.rowcount == 0:
            conn.close()
            return "해당 검사 기록이 없습니다.", 404

        conn.commit()
        conn.close()

        return redirect("/records")

    row = conn.execute(
        "SELECT * FROM inspections WHERE id = ?",
        (record_id,)
    ).fetchone()
    conn.close()

    if row is None:
        return "해당 검사 기록이 없습니다.", 404

    return render_template("edit.html", row=row)

@app.route("/delete/<int:record_id>", methods=["POST"])
def delete_record(record_id):
    conn = get_db()

    cursor = conn.execute(
        "DELETE FROM inspections WHERE id = ?",
        (record_id,)
    )

    if cursor.rowcount == 0:
        conn.close()
        return "해당 검사 기록이 없습니다.", 404

    conn.commit()
    conn.close()

    return redirect("/records")

@app.route("/dashboard")
def dashboard():
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    conn = get_db()

    product_stats = conn.execute("""
            SELECT product,
                   COUNT(*) AS record_count,
                   SUM(rebrazing) AS total_rebrazing,
                   SUM(defect) AS total_defect
            FROM inspections
            GROUP BY product
            ORDER BY product
        """).fetchall()

    shift_stats = conn.execute("""
            SELECT shift,
                   COUNT(*) AS record_count,
                   SUM(rebrazing) AS total_rebrazing,
                   SUM(defect) AS total_defect
            FROM inspections
            GROUP BY shift
            ORDER BY shift
        """).fetchall()

    date_stats = conn.execute("""
        SELECT date,
               COUNT(*) AS record_count,
               SUM(rebrazing) AS total_rebrazing,
               SUM(defect) AS total_defect
        FROM inspections
        GROUP BY date
        ORDER BY date DESC
    """).fetchall()

    summary_sql = """
        SELECT date,
               product,
               shift,
               COUNT(*) AS record_count,
               SUM(rebrazing) AS total_rebrazing,
               SUM(defect) AS total_defect
        FROM inspections
        WHERE 1=1
    """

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

    daily_summary = conn.execute(
        summary_sql, summary_params
    ).fetchall()

    conn.close()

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

@app.route("/download_csv")
def download_csv():
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "검사 날짜",
        "제품명",
        "근무조",
        "기록 건수",
        "재브레이징 합계",
        "불량 합계"
    ])

    conn = get_db()

    summary_sql = """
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

    for row in rows:
        writer.writerow([
            row[0],
            row[1],
            row[2],
            row[3],
            row[4],
            row[5]
        ])

    csv_data = "\ufeff" + output.getvalue()

    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=qflow_test.csv"
        }
    )

@app.route("/download_records_csv")
def download_records_csv():
    search_date = request.args.get("date", "")
    search_product = request.args.get("product", "").strip()
    search_shift = request.args.get("shift", "")

    conn = get_db()

    sql = """
        SELECT date, product, shift,
               rebrazing, defect, good_qty, furnace
        FROM inspections
        WHERE 1=1
    """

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

    for row in rows:
        writer.writerow([
            value if value is not None else ""
            for value in row
        ])

    csv_data = "\ufeff" + output.getvalue()

    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
                "attachment; filename=qflow_records.csv"
        }
    )

@app.route("/daily-report")
def daily_report():
    selected_date = request.args.get("date") or date.today().isoformat()

    try:
        date.fromisoformat(selected_date)
    except ValueError:
        selected_date = date.today().isoformat()

    conn = get_db()

    records = conn.execute(
        """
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
        """,
        (selected_date,)
    ).fetchall()

    furnace_records = conn.execute(
        """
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
        """,
        (selected_date,)
    ).fetchall()

    conn.close()

    return render_template(
        "daily_report.html",
        selected_date=selected_date,
        print_date=date.today().isoformat(),
        records=records,
        furnace_records=furnace_records
    )

@app.route("/ai-chat")
def ai_chat():
    question = request.args.get("question", "").strip()
    answer = ""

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

    def get_date_trend_summary(start_date, end_date):
        conn = get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(
                """
                SELECT
                    date,
                    COUNT(*) AS record_count,
                    COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                    COALESCE(SUM(defect), 0) AS total_defect
                FROM inspections
                WHERE date BETWEEN ? AND ?
                GROUP BY date
                ORDER BY date
                """,
                (start_date, end_date)
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return f"{start_date}부터 {end_date}까지 등록된 검사 기록이 없습니다."

        lines = [f"[{start_date} ~ {end_date} 날짜별 검사 기록]"]

        for row in rows:
            lines.append(
                f"날짜: {row['date']}, "
                f"기록 건수: {row['record_count']}, "
                f"재브레이징: {row['total_rebrazing']}건, "
                f"불량: {row['total_defect']}건"
            )

        return "\n".join(lines)


    def get_product_shift_summary(selected_date, product, shift):
        conn = get_db()
        conn.row_factory = sqlite3.Row

        try:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS record_count,
                    COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                    COALESCE(SUM(defect), 0) AS total_defect
                FROM inspections
                WHERE date = ? AND product = ? AND shift = ?
                """,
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

    def get_shift_inspection_summary(selected_date):
        conn = get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(
                """
                SELECT
                    shift,
                    COUNT(*) AS record_count,
                    COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                    COALESCE(SUM(defect), 0) AS total_defect
                FROM inspections
                WHERE date = ?
                GROUP BY shift
                ORDER BY shift
                """,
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

    def get_daily_inspection_summary(selected_date):
        conn = get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(
                """
                SELECT product,
                       COUNT(*) AS record_count,
                       COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                       COALESCE(SUM(defect), 0) AS total_defect
                FROM inspections
                WHERE date = ?
                GROUP BY product
                ORDER BY product
                """,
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

    def get_inspection_summary():
        conn = get_db()
        conn.row_factory = sqlite3.Row

        try:
            rows = conn.execute(
                """
                SELECT
                    product,
                    COUNT(*) AS record_count,
                    COALESCE(SUM(rebrazing), 0) AS total_rebrazing,
                    COALESCE(SUM(defect), 0) AS total_defect
                FROM inspections
                GROUP BY product
                ORDER BY product
                """
            ).fetchall()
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

    def ask_llm(question):
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

        knowledge = search_knowledge(question)
        date_matches = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", question)
        date_match = re.search(
            r"(?<!\d)(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일(?!\d)|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)",
            question
        )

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

        elif date_match:
            if date_match.group(1):
                selected_date = (
                    f"{int(date_match.group(1)):04d}-"
                    f"{int(date_match.group(2)):02d}-"
                    f"{int(date_match.group(3)):02d}"
                )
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

        knowledge = f"{knowledge}\n\n{inspection_summary}"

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

        return response.output_text

    if question:
        if "오늘" in question and "재브레이징" in question:
            today = date_type.today().isoformat()

            conn = get_db()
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

        elif "오늘" in question and "불량" in question:
            today = date_type.today().isoformat()

            conn = get_db()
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

        else:
            try:
                answer = ask_llm(question)



            except Exception:
                app.logger.exception("LLM 호출 실패")
                answer = "AI 답변을 가져오지 못했습니다. API 설정과 연결 상태를 확인해 주세요."

    return render_template(
        "ai_chat.html",
        question=question,
        answer=answer
    )

if __name__ == "__main__":
    init_db()
    app.run(debug=False, port=5001)