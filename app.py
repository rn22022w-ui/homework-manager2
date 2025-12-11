import streamlit as st
import sqlite3
import json
import os
import base64
from datetime import date, datetime

DB_PATH = "homework.db"
UPLOAD_DIR = "uploads"  # 課題解答例ファイルの保存先


# =========================
# DB 初期化＆共通関数
# =========================
def init_db():
    """SQLite のテーブルを作成"""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # 時間割テーブル（曜日×時限で一意）
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS timetable (
            weekday TEXT NOT NULL,
            period  TEXT NOT NULL,
            subject TEXT,
            PRIMARY KEY (weekday, period)
        )
        """
    )

    # 宿題テーブル
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS homework (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            subject    TEXT NOT NULL,
            content    TEXT NOT NULL,
            due_date   TEXT NOT NULL,           -- "YYYY-MM-DD" 形式
            status     TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
        """
    )

    # 課題解答例テーブル
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS answer_examples (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            subject    TEXT NOT NULL,
            file_name  TEXT NOT NULL,
            file_path  TEXT NOT NULL,
            mime_type  TEXT NOT NULL,
            uploaded_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
        """
    )

    conn.commit()
    conn.close()


def get_conn():
    """毎回新しく DB 接続を作る（簡単な実装）"""
    return sqlite3.connect(DB_PATH)


# ================
# 時間割関連
# ================
WEEKDAYS = [
    ("mon", "月"),
    ("tue", "火"),
    ("wed", "水"),
    ("thu", "木"),
    ("fri", "金"),
]

PERIODS = [
    ("1_2", "1/2限"),
    ("3_4", "3/4限"),
    ("5_6", "5/6限"),
    ("7_8", "7/8限"),
]


def load_timetable():
    """
    時間割を { (weekday_key, period_key): subject } の dict で返す
    """
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT weekday, period, subject FROM timetable")
    rows = cur.fetchall()
    conn.close()

    data = {}
    for w, p, s in rows:
        data[(w, p)] = s if s is not None else ""
    return data


def save_timetable(data_dict):
    """
    data_dict: { (weekday_key, period_key): subject }
    を timetable テーブルに保存（全マス分を upsert）
    """
    conn = get_conn()
    cur = conn.cursor()

    for (w, p), subj in data_dict.items():
        cur.execute(
            """
            INSERT INTO timetable (weekday, period, subject)
            VALUES (?, ?, ?)
            ON CONFLICT(weekday, period)
            DO UPDATE SET subject = excluded.subject
            """,
            (w, p, subj),
        )

    conn.commit()
    conn.close()


# ===================
# 宿題関連
# ===================
def add_homework(subject, content, due_date_obj, status):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO homework (subject, content, due_date, status)
        VALUES (?, ?, ?, ?)
        """,
        (subject, content, due_date_obj.isoformat(), status),
    )
    conn.commit()
    conn.close()


def get_homeworks():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, subject, content, due_date, status
        FROM homework
        ORDER BY due_date ASC, id ASC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return rows


def update_homework_status(hw_id, new_status):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE homework SET status = ? WHERE id = ?",
        (new_status, hw_id),
    )
    conn.commit()
    conn.close()


def delete_homework(hw_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM homework WHERE id = ?", (hw_id,))
    conn.commit()
    conn.close()


# ===================
# 課題解答例（ファイル）関連
# ===================
def add_answer_example(subject, file_name, file_path, mime_type):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO answer_examples (subject, file_name, file_path, mime_type)
        VALUES (?, ?, ?, ?)
        """,
        (subject, file_name, file_path, mime_type),
    )
    conn.commit()
    conn.close()


def get_answer_examples():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, subject, file_name, file_path, mime_type, uploaded_at
        FROM answer_examples
        ORDER BY uploaded_at DESC, id DESC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return rows


# ===================
# Streamlit UI - 時間割
# ===================
def timetable_tab():
    st.subheader("時間割入力ページ")

    st.write("曜日（**月〜金**）×時限（**1/2限, 3/4限, 5/6限, 7/8限**）の時間割を入力します。")
    st.write("ここに入力した科目名は、宿題登録ページや解答例ページの科目リストにも反映されます。")

    # 既存時間割読み込み
    current = load_timetable()

    # 初回のみ session_state を DB で初期化
    for w_key, _ in WEEKDAYS:
        for p_key, _ in PERIODS:
            widget_key = f"tt_{w_key}_{p_key}"
            if widget_key not in st.session_state:
                st.session_state[widget_key] = current.get((w_key, p_key), "")

    # 表形式で入力
    with st.form("timetable_form"):
        # ヘッダ行
        head_cols = st.columns(len(WEEKDAYS) + 1)
        head_cols[0].markdown("**時限**")
        for i, (_, w_label) in enumerate(WEEKDAYS):
            head_cols[i + 1].markdown(f"**{w_label}**")

        # 各行（時限）
        for p_key, p_label in PERIODS:
            row_cols = st.columns(len(WEEKDAYS) + 1)
            row_cols[0].markdown(f"**{p_label}**")

            for i, (w_key, _) in enumerate(WEEKDAYS):
                widget_key = f"tt_{w_key}_{p_key}"
                row_cols[i + 1].text_input(
                    label=" ",
                    key=widget_key,
                    label_visibility="collapsed",
                )

        submitted = st.form_submit_button("時間割を保存")

    if submitted:
        # session_state から dict を組み立てて保存
        new_data = {}
        for w_key, _ in WEEKDAYS:
            for p_key, _ in PERIODS:
                widget_key = f"tt_{w_key}_{p_key}"
                subj = st.session_state.get(widget_key, "").strip()
                new_data[(w_key, p_key)] = subj
        save_timetable(new_data)
        st.success("時間割を保存しました。")

    st.markdown("---")
    st.markdown("### 時間割のエクスポート / インポート")

    col1, col2 = st.columns(2)

    # ---- JSON ダウンロード ----
    with col1:
        st.markdown("#### JSON ダウンロード")

        timetable_json_struct = {}
        for w_key, _ in WEEKDAYS:
            timetable_json_struct[w_key] = {}
            for p_key, _ in PERIODS:
                widget_key = f"tt_{w_key}_{p_key}"
                subj = st.session_state.get(widget_key, "")
                timetable_json_struct[w_key][p_key] = subj

        json_str = json.dumps(timetable_json_struct, ensure_ascii=False, indent=2)

        st.download_button(
            label="時間割を JSON でダウンロード",
            data=json_str,
            file_name="timetable.json",
            mime="application/json",
        )

    # ---- JSON インポート ----
    with col2:
        st.markdown("#### JSON インポート")

        uploaded_file = st.file_uploader(
            "時間割 JSON ファイルを選択してください",
            type="json",
            accept_multiple_files=False,
        )

        if uploaded_file is not None:
            try:
                text = uploaded_file.read().decode("utf-8")
                data = json.loads(text)

                new_data = {}
                for w_key, _ in WEEKDAYS:
                    day_dict = data.get(w_key, {})
                    for p_key, _ in PERIODS:
                        subj = day_dict.get(p_key, "")
                        subj = "" if subj is None else str(subj)
                        widget_key = f"tt_{w_key}_{p_key}"
                        st.session_state[widget_key] = subj
                        new_data[(w_key, p_key)] = subj

                save_timetable(new_data)
                st.success("時間割 JSON をインポートして反映しました。")
                st.rerun()
            except Exception as e:
                st.error(f"JSON の読み込みに失敗しました: {e}")


# ===================
# Streamlit UI - 宿題
# ===================
def homework_tab():
    st.subheader("宿題ページ")

    st.write(
        "科目・内容・提出日・ステータスを登録します。"
        "URL を仲間内で共有すれば、誰かが登録した宿題をみんなで共有できます。"
    )

    timetable = load_timetable()
    subjects_from_timetable = sorted({subj for subj in timetable.values() if subj})

    st.markdown("### 宿題を登録")

    if subjects_from_timetable:
        base_options = subjects_from_timetable + ["その他（手入力）"]
        selected = st.selectbox("科目（時間割から選択）", base_options)
        manual_subject = ""
        if selected == "その他（手入力）":
            manual_subject = st.text_input("科目名を入力してください")
        subject_for_save = manual_subject if manual_subject else selected
    else:
        st.info("時間割が未入力です。科目は手入力してください。")
        subject_for_save = st.text_input("科目名")

    content = st.text_area("内容")
    due_date = st.date_input("提出日", value=date.today())
    status = st.selectbox("ステータス", ["未着手", "作業中", "完了"])

    if st.button("追加"):
        if not subject_for_save.strip():
            st.warning("科目名を入力してください。")
        elif not content.strip():
            st.warning("宿題の内容を入力してください。")
        else:
            add_homework(subject_for_save.strip(), content.strip(), due_date, status)
            st.success("宿題を登録しました。")
            st.rerun()

    st.markdown("### 宿題一覧")

    rows = get_homeworks()
    if not rows:
        st.write("現在登録されている宿題はありません。")
        return

    today = date.today()

    for hw_id, subject, content, due_str, status in rows:
        cols = st.columns([2, 4, 2, 2, 1])

        try:
            due_obj = datetime.strptime(due_str, "%Y-%m-%d").date()
        except Exception:
            due_obj = None

        with cols[0]:
            st.markdown(f"**{subject}**")

        with cols[1]:
            st.write(content)

        with cols[2]:
            if due_obj:
                label = f"提出日: {due_obj.strftime('%Y-%m-%d')}"
                if due_obj < today:
                    label += "  ⚠️締切超過"
                elif due_obj == today:
                    label += "  ⏰今日が締切"
                st.write(label)
            else:
                st.write(f"提出日: {due_str}")

        with cols[3]:
            options = ["未着手", "作業中", "完了"]
            try:
                idx = options.index(status)
            except ValueError:
                idx = 0
            new_status = st.selectbox(
                "ステータス",
                options,
                index=idx,
                key=f"status_{hw_id}",
            )
            if new_status != status:
                update_homework_status(hw_id, new_status)
                st.rerun()

        with cols[4]:
            if st.button("削除", key=f"delete_{hw_id}"):
                delete_homework(hw_id)
                st.rerun()


# ===================
# Streamlit UI - 課題解答例
# ===================
def answer_examples_tab():
    st.subheader("課題解答例")

    st.write(
        "科目を選び、PDF / JPG / PNG 形式の解答例ファイルをアップロードして共有します。"
        "画像はその場で表示、PDFは新しいタブで開けるリンクを表示します。"
    )

    timetable = load_timetable()
    subjects_from_timetable = sorted({subj for subj in timetable.values() if subj})

    st.markdown("### 解答例をアップロード")

    if subjects_from_timetable:
        base_options = subjects_from_timetable + ["その他（手入力）"]
        selected = st.selectbox("科目（時間割から選択）", base_options, key="ans_subject_select")
        manual_subject = ""
        if selected == "その他（手入力）":
            manual_subject = st.text_input("科目名を入力してください（解答例）", key="ans_subject_manual")
        subject_for_save = manual_subject if manual_subject else selected
    else:
        st.info("時間割が未入力です。科目は手入力してください。")
        subject_for_save = st.text_input("科目名（解答例）", key="ans_subject_manual_only")

    uploaded_files = st.file_uploader(
        "PDF / JPG / PNG ファイルをアップロード（複数可）",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        key="ans_file_uploader",
    )

    if st.button("アップロード"):
        if not subject_for_save.strip():
            st.warning("科目名を入力してください。")
        elif not uploaded_files:
            st.warning("アップロードするファイルを選択してください。")
        else:
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            saved_count = 0

            for f in uploaded_files:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                safe_name = f"{timestamp}_{f.name}"
                file_path = os.path.join(UPLOAD_DIR, safe_name)

                with open(file_path, "wb") as out:
                    out.write(f.read())

                mime_type = f.type or "application/octet-stream"
                add_answer_example(subject_for_save.strip(), f.name, file_path, mime_type)
                saved_count += 1

            st.success(f"{saved_count} 件の解答例をアップロードしました。")
            st.rerun()

    st.markdown("---")
    st.markdown("### アップロード済み解答例")

    search_query = st.text_input("科目名で検索（部分一致）", value="", key="ans_search")

    rows = get_answer_examples()
    if not rows:
        st.write("まだ解答例は登録されていません。")
        return

    if search_query.strip():
        q = search_query.strip().lower()
        filtered = [
            row for row in rows
            if q in row[1].lower()
        ]
    else:
        filtered = rows

    if not filtered:
        st.write("条件に一致する解答例はありません。")
        return

    for ans_id, subject, file_name, file_path, mime_type, uploaded_at in filtered:
        st.markdown("---")
        cols = st.columns([3, 3, 2, 2])

        with cols[0]:
            st.markdown(f"**科目:** {subject}")
            st.write(f"ファイル名: {file_name}")
            st.caption(f"アップロード日時: {uploaded_at}")
            st.write(f"形式: {mime_type}")

        # ウェブ上で閲覧
        with cols[1]:
            st.markdown("**ウェブ上で閲覧**")
            if os.path.exists(file_path):
                # 画像: その場で表示
                if mime_type.startswith("image/"):
                    st.image(file_path, use_column_width=True)
                # PDF: 新しいタブで開くリンク
                elif mime_type == "application/pdf" or file_name.lower().endswith(".pdf"):
                    try:
                        with open(file_path, "rb") as f:
                            pdf_bytes = f.read()
                        b64_pdf = base64.b64encode(pdf_bytes).decode("utf-8")
                        href = f'<a href="data:application/pdf;base64,{b64_pdf}" target="_blank">新しいタブで開く</a>'
                        st.markdown(href, unsafe_allow_html=True)
                    except Exception as e:
                        st.error(f"PDF のリンク生成に失敗しました: {e}")
                else:
                    st.info("このファイル形式のプレビューには対応していません。")
            else:
                st.error("ファイルが見つかりませんでした。")

        # ダウンロード
        with cols[2]:
            st.markdown("**ダウンロード**")
            if os.path.exists(file_path):
                with open(file_path, "rb") as f:
                    st.download_button(
                        label="ダウンロード",
                        data=f,
                        file_name=file_name,
                        mime=mime_type,
                        key=f"download_{ans_id}",
                    )
            else:
                st.error("ファイルが見つかりませんでした。")

        with cols[3]:
            st.empty()


# ===================
# main
# ===================
def main():
    st.set_page_config(page_title="課題管理アプリ", layout="wide")
    st.title("課題管理アプリ")

    os.makedirs(UPLOAD_DIR, exist_ok=True)

    init_db()

    tab1, tab2, tab3 = st.tabs(["時間割", "宿題", "課題解答例"])

    with tab1:
        timetable_tab()

    with tab2:
        homework_tab()

    with tab3:
        answer_examples_tab()


if __name__ == "__main__":
    main()
