# motopuppu/views/touring.py
import json
from datetime import datetime, date, timezone, timedelta
import requests
import time # ◀◀◀ timeモジュールをインポート

from flask import (
    Blueprint, flash, redirect, render_template, request, url_for, current_app, jsonify
)
from sqlalchemy import func
from sqlalchemy.orm import joinedload, subqueryload

# ▼▼▼ インポート文を修正 ▼▼▼
from flask_login import login_required, current_user
# ▲▲▲ 変更ここまで ▲▲▲
from ..models import db, Motorcycle, TouringLog, TouringSpot, TouringScrapbookEntry
from ..forms import TouringLogForm
from ..services import CryptoService

touring_bp = Blueprint('touring', __name__, url_prefix='/touring')

from ..utils.view_helpers import get_motorcycle_or_404
# ▼▼▼ 絵文字キャッシュ用の変数をグローバルスコープに定義 ▼▼▼
emoji_cache = {
    "data": None,
    "timestamp": 0
}
CACHE_DURATION_SECONDS = 86400  # 24時間 (60秒 * 60分 * 24時間)
# ▲▲▲ 変更ここまで ▲▲▲

@touring_bp.route('/<int:vehicle_id>')
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def list_logs(vehicle_id):
    """指定された車両のツーリングログ一覧を表示する"""
    motorcycle = get_motorcycle_or_404(vehicle_id)
    spot_count_subq = db.session.query(
        TouringSpot.touring_log_id,
        func.count(TouringSpot.id).label('spot_count')
    ).group_by(TouringSpot.touring_log_id).subquery()
    
    scrapbook_count_subq = db.session.query(
        TouringScrapbookEntry.touring_log_id,
        func.count(TouringScrapbookEntry.id).label('scrapbook_count')
    ).group_by(TouringScrapbookEntry.touring_log_id).subquery()

    logs_with_counts = db.session.query(
        TouringLog,
        spot_count_subq.c.spot_count,
        scrapbook_count_subq.c.scrapbook_count
    ).filter(TouringLog.motorcycle_id == vehicle_id)\
    .outerjoin(spot_count_subq, TouringLog.id == spot_count_subq.c.touring_log_id)\
    .outerjoin(scrapbook_count_subq, TouringLog.id == scrapbook_count_subq.c.touring_log_id)\
    .order_by(TouringLog.is_draft.desc(), TouringLog.touring_date.desc(), TouringLog.id.desc()).all()

    template_name = 'beta/touring_list_beta.html' if current_user.use_beta_ui else 'touring/list_logs.html'
    return render_template(template_name, motorcycle=motorcycle, logs_with_counts=logs_with_counts)


@touring_bp.route('/<int:vehicle_id>/create', methods=['GET', 'POST'])
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def create_log(vehicle_id):
    """新しいツーリングログを作成する"""
    motorcycle = get_motorcycle_or_404(vehicle_id)
    form = TouringLogForm()

    if form.validate_on_submit():
        new_log = TouringLog(
            # ▼▼▼ g.user.id を current_user.id に変更 ▼▼▼
            user_id=current_user.id,
            # ▲▲▲ 変更ここまで ▲▲▲
            motorcycle_id=motorcycle.id,
            title=form.title.data,
            touring_date=form.touring_date.data,
            memo=form.memo.data,
            is_draft=form.save_draft.data
        )
        db.session.add(new_log)
        try:
            db.session.flush()
            process_spots_and_scrapbook(new_log, form)
            db.session.commit()
            if new_log.is_draft:
                flash('ツーリングログを途中保存しました。トップページから続きを記録できます。', 'success')
                return redirect(url_for('main.dashboard'))
            flash('新しいツーリングログを作成しました。', 'success')
            return redirect(url_for('touring.detail_log', log_id=new_log.id))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error creating touring log: {e}", exc_info=True)
            flash('ツーリングログの作成中にエラーが発生しました。', 'danger')

    template_name = 'beta/touring_form_beta.html' if current_user.use_beta_ui else 'touring/touring_log_form.html'
    return render_template(template_name, form=form, motorcycle=motorcycle, form_action='add')


@touring_bp.route('/<int:log_id>/edit', methods=['GET', 'POST'])
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def edit_log(log_id):
    """ツーリングログを編集する"""
    # ▼▼▼ g.user.id を current_user.id に変更 ▼▼▼
    log = TouringLog.query.filter_by(id=log_id, user_id=current_user.id).first_or_404()
    # ▲▲▲ 変更ここまで ▲▲▲
    motorcycle = log.motorcycle
    form = TouringLogForm(obj=log)
    
    if form.validate_on_submit():
        try:
            log.title = form.title.data
            log.touring_date = form.touring_date.data
            log.memo = form.memo.data
            log.updated_at = db.func.now()
            if form.save_draft.data:
                log.is_draft = True
            elif form.submit.data:
                log.is_draft = False
            
            process_spots_and_scrapbook(log, form)
            db.session.commit()
            if log.is_draft:
                flash('ツーリングログを途中保存しました。トップページから続きを記録できます。', 'success')
                return redirect(url_for('main.dashboard'))
            flash('ツーリングログを更新しました。', 'success')
            return redirect(url_for('touring.detail_log', log_id=log.id))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error updating touring log {log_id}: {e}", exc_info=True)
            flash('ツーリングログの更新中にエラーが発生しました。', 'danger')

    if request.method == 'GET':
        spots_data = [{'spot_name': s.spot_name, 'memo': s.memo or '', 'photo_link_url': s.photo_link_url or ''} for s in log.spots]
        form.spots_data.data = json.dumps(spots_data)
        
        note_ids = [entry.misskey_note_id for entry in log.scrapbook_entries]
        form.scrapbook_note_ids.data = json.dumps(note_ids)

    template_name = 'beta/touring_form_beta.html' if current_user.use_beta_ui else 'touring/touring_log_form.html'
    return render_template(template_name, form=form, motorcycle=motorcycle, log=log, form_action='edit')


def process_spots_and_scrapbook(log, form):
    """検証済みのデータを置き換える。確定・ロールバックは呼び出し元で行う。"""
    TouringSpot.query.filter_by(touring_log_id=log.id).delete()
    TouringScrapbookEntry.query.filter_by(touring_log_id=log.id).delete()
    for index, spot in enumerate(json.loads(form.spots_data.data or '[]')):
        if spot.get('spot_name', '').strip():
            db.session.add(TouringSpot(
                touring_log_id=log.id,
                spot_name=spot['spot_name'],
                memo=spot.get('memo', ''),
                photo_link_url=spot.get('photo_link_url', ''),
                order=index,
            ))

    note_ids = json.loads(form.scrapbook_note_ids.data or '[]')
    for note_id in dict.fromkeys(note_ids):
        db.session.add(TouringScrapbookEntry(touring_log_id=log.id, misskey_note_id=note_id))


@touring_bp.route('/<int:log_id>/delete', methods=['POST'])
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def delete_log(log_id):
    """ツーリングログを削除する"""
    # ▼▼▼ g.user.id を current_user.id に変更 ▼▼▼
    log = TouringLog.query.filter_by(id=log_id, user_id=current_user.id).first_or_404()
    # ▲▲▲ 変更ここまで ▲▲▲
    vehicle_id = log.motorcycle_id
    try:
        db.session.delete(log)
        db.session.commit()
        flash('ツーリングログを削除しました。', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting touring log {log_id}: {e}", exc_info=True)
        flash('ツーリングログの削除中にエラーが発生しました。', 'danger')
    return redirect(url_for('touring.list_logs', vehicle_id=vehicle_id))


@touring_bp.route('/<int:log_id>/detail')
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def detail_log(log_id):
    """ツーリングログの詳細ページ"""
    # ▼▼▼ g.user.id を current_user.id に変更 ▼▼▼
    log = TouringLog.query.options(
        subqueryload(TouringLog.spots),
        subqueryload(TouringLog.scrapbook_entries)
    ).filter_by(id=log_id, user_id=current_user.id).first_or_404()
    template_name = 'beta/touring_detail_beta.html' if current_user.use_beta_ui else 'touring/detail_log.html'
    emoji_api_url = url_for('touring.fetch_emojis_api')
    return render_template(template_name, log=log, emoji_api_url=emoji_api_url)


@touring_bp.route('/api/misskey_notes')
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def fetch_misskey_notes_api():
    """指定された日付のMisskeyノートを取得する内部API"""
    date_str = request.args.get('date')
    if not date_str:
        return jsonify({"error": "Date parameter is required"}), 400

    try:
        target_date = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": "Invalid date format"}), 400

    # ▼▼▼ g.user を current_user に変更 ▼▼▼
    if not current_user.encrypted_misskey_api_token:
        return jsonify({"error": "Misskey API token not found."}), 403

    try:
        crypto = CryptoService()
        api_token = crypto.decrypt(current_user.encrypted_misskey_api_token)
    except Exception as e:
        current_app.logger.error(f"Failed to decrypt API token for user {current_user.id}: {e}")
        return jsonify({"error": "Failed to decrypt API token."}), 500
    # ▲▲▲ 変更ここまで ▲▲▲

    jst = timezone(timedelta(hours=9))
    start_dt_local = datetime.combine(target_date, datetime.min.time(), tzinfo=jst)
    end_dt_local = datetime.combine(target_date, datetime.max.time(), tzinfo=jst)
    
    since_ts = int(start_dt_local.timestamp() * 1000)
    until_ts = int(end_dt_local.timestamp() * 1000)

    misskey_instance_url = current_app.config.get('MISSKEY_INSTANCE_URL', 'https://misskey.io')
    api_url = f"{misskey_instance_url}/api/users/notes"
    
    headers = {'Content-Type': 'application/json'}
    payload = {
        'i': api_token,
        # ▼▼▼ g.user を current_user に変更 ▼▼▼
        'userId': current_user.misskey_user_id,
        # ▲▲▲ 変更ここまで ▲▲▲
        'sinceDate': since_ts,
        'untilDate': until_ts,
        'includeMyRenotes': False,
        'withChannelNotes': True,
        'limit': 100
    }
    
    try:
        response = requests.post(api_url, headers=headers, json=payload, timeout=15)
        response.raise_for_status()
        notes = response.json()
        
        filtered_notes = [
            {
                'id': note.get('id'),
                'text': note.get('text'),
                'files': note.get('files'),
                'createdAt': note.get('createdAt')
            } for note in notes
        ]
        return jsonify(sorted(filtered_notes, key=lambda x: x['createdAt']))
    except requests.RequestException as e:
        current_app.logger.error(f"Failed to fetch Misskey notes: {e}")
        return jsonify({"error": "Misskey APIへの接続に失敗しました。"}), 502
    except Exception as e:
        current_app.logger.error(f"An unexpected error occurred while fetching notes: {e}", exc_info=True)
        return jsonify({"error": "ノートの取得中に予期せぬエラーが発生しました。"}), 500

@touring_bp.route('/api/fetch_note_details', methods=['POST'])
@login_required # ▼▼▼ デコレータを修正 ▼▼▼
def fetch_note_details_api():
    """ノートIDのリストを受け取り、Misskeyから詳細情報を取得して返すAPI"""
    note_ids = request.json.get('note_ids')
    if not note_ids or not isinstance(note_ids, list):
        return jsonify({"error": "note_ids (list) is required"}), 400

    # ▼▼▼ g.user を current_user に変更 ▼▼▼
    if not current_user.encrypted_misskey_api_token:
        return jsonify({"error": "Misskey API token not found."}), 403

    try:
        crypto = CryptoService()
        api_token = crypto.decrypt(current_user.encrypted_misskey_api_token)
    except Exception:
        return jsonify({"error": "Failed to decrypt API token."}), 500
    # ▲▲▲ 変更ここまで ▲▲▲
    
    misskey_instance_url = current_app.config.get('MISSKEY_INSTANCE_URL', 'https://misskey.io')
    api_url = f"{misskey_instance_url}/api/notes/show"
    headers = {'Content-Type': 'application/json'}
    
    note_details = {}
    for note_id in note_ids:
        payload = {'i': api_token, 'noteId': note_id}
        try:
            response = requests.post(api_url, headers=headers, json=payload, timeout=5)
            if response.status_code == 200:
                note_details[note_id] = response.json()
            else:
                note_details[note_id] = None
        except requests.RequestException:
            note_details[note_id] = None

    return jsonify(note_details)


@touring_bp.route('/api/emojis')
@login_required
def fetch_emojis_api():
    """絵文字データを返すAPIエンドポイント（キャッシュ付き）"""
    current_time = time.time()
    
    if emoji_cache["data"] and (current_time - emoji_cache["timestamp"] < CACHE_DURATION_SECONDS):
        emojis_data = json.loads(emoji_cache["data"])
    else:
        try:
            misskey_instance_url = current_app.config.get('MISSKEY_INSTANCE_URL', 'https://misskey.io')
            response = requests.post(f"{misskey_instance_url}/api/emojis", json={}, timeout=10)
            response.raise_for_status()
            emojis_data = response.json().get("emojis", [])
            emoji_cache["data"] = json.dumps(emojis_data)
            emoji_cache["timestamp"] = current_time
        except Exception as e:
            current_app.logger.error(f"Failed to fetch Misskey emojis: {e}")
            if emoji_cache["data"]:
                emojis_data = json.loads(emoji_cache["data"])
            else:
                emojis_data = []
    
    # 検索フィルタ（オプショナル）
    query = request.args.get('q', '').strip().lower()
    if query:
        emojis_data = [e for e in emojis_data if query in e.get('name', '').lower() or any(query in alias.lower() for alias in e.get('aliases', []))]
    
    resp = jsonify(emojis_data)
    resp.headers['Cache-Control'] = 'public, max-age=3600'
    return resp
