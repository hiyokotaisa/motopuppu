# motopuppu/views/main.py
from flask import (
    Blueprint, render_template, redirect, url_for, g, flash,
    current_app, jsonify, request
)
from datetime import date, timedelta, datetime, timezone
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo
from ..models import db, User, Motorcycle, FuelEntry, MaintenanceEntry, GeneralNote, ActivityLog, Event, EventParticipant, ParticipationStatus, TouringLog
from sqlalchemy.orm import joinedload
from sqlalchemy import func, or_, and_
import math
import os
import json

from .. import services
from flask_login import login_required, current_user
from ..utils.lap_time_utils import format_seconds_to_time


main_bp = Blueprint('main', __name__)

# --- 定数定義 ---
# 利用可能な全ウィジェットのIDリスト
ALL_AVAILABLE_WIDGETS = [
    'nyanpuppu',
    'reminders',
    'events',
    'stats',
    'vehicles',
    'timeline',
    'circuit',
    'calendar'
]

# --- ヘルパー関数 ---

def get_pending_touring_logs():
    """完了するまで、車両・日付・ウィジェット設定に関係なく再開できるようにする。"""
    return TouringLog.query.options(joinedload(TouringLog.motorcycle)).filter_by(
        user_id=current_user.id, is_draft=True,
    ).order_by(TouringLog.updated_at.desc(), TouringLog.id.desc()).all()


def parse_period_from_request(req):
    """リクエストから期間パラメータを解析し、開始日と終了日のオブジェクトを返す"""
    period = req.args.get('period', 'all')
    custom_start_date_str = req.args.get('start_date', '')
    custom_end_date_str = req.args.get('end_date', '')

    end_date_obj = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    start_date_obj = None

    try:
        if period == '1m':
            start_date_obj = end_date_obj - relativedelta(months=1)
        elif period == '6m':
            start_date_obj = end_date_obj - relativedelta(months=6)
        elif period == '1y':
            start_date_obj = end_date_obj - relativedelta(years=1)
        elif period == 'custom' and custom_start_date_str and custom_end_date_str:
            start_date_obj = date.fromisoformat(custom_start_date_str)
            end_date_obj = date.fromisoformat(custom_end_date_str)
            if start_date_obj > end_date_obj:
                # HTMXリクエストの場合はフラッシュメッセージを出さないなどの制御も可能だが今回はそのまま
                flash('開始日は終了日より前の日付を選択してください。', 'warning')
                start_date_obj, end_date_obj = end_date_obj, start_date_obj
    except (ValueError, TypeError):
        flash('無効な日付形式です。YYYY-MM-DD形式で入力してください。', 'danger')
        period = 'all'
        start_date_obj = None
        end_date_obj = datetime.now(ZoneInfo("Asia/Tokyo")).date()

    if start_date_obj:
        end_date_obj = end_date_obj + timedelta(days=1)

    return period, start_date_obj, end_date_obj


# --- ルート定義 ---
@main_bp.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))

    announcements_for_modal, _ = services.get_announcements()

    return render_template('index.html', announcements=announcements_for_modal)


@main_bp.route('/api/announcements/modal')
@login_required
def announcements_modal_api():
    """ナビゲーションバーからの呼び出し用: お知らせモーダルのHTMLを返す"""
    announcements_for_modal, _ = services.get_announcements()

    return render_template('_announcements_modal.html', announcements=announcements_for_modal)


@main_bp.route('/dashboard')
@login_required
def dashboard():
    """
    メインのダッシュボードルート。
    """
    # ▼▼▼ 軽量ダッシュボードへのリダイレクト判定 ▼▼▼
    # ユーザー設定が有効、かつURLパラメータで 'mode=full' が指定されていない場合リダイレクト
    if current_user.use_lite_dashboard and request.args.get('mode') != 'full':
        return redirect(url_for('main.dashboard_lite'))
    # ▲▲▲ 判定ここまで ▲▲▲

    # ▼▼▼ Beta UI判定 ▼▼▼
    use_beta = current_user.use_beta_ui and request.args.get('mode') != 'classic'
    # ▲▲▲ Beta UI判定ここまで ▲▲▲

    """
    重い処理（統計、車両詳細、タイムライン、イベント、リマインダー、サーキット、にゃんぷっぷー）はここでは行わず、HTMXによって後から読み込まれる。
    """
    # 1. 基本データの準備 (ナビゲーションバーなどで必要)
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).order_by(
        Motorcycle.is_default.desc(), Motorcycle.name).all()
    pending_touring_logs = get_pending_touring_logs()

    start_initial_tutorial = False
    if not current_user.completed_tutorials.get('initial_setup') and not user_motorcycles_all and not pending_touring_logs:
        start_initial_tutorial = True
    elif not user_motorcycles_all and not pending_touring_logs:
        flash('ようこそ！最初に利用する車両を登録してください。', 'info')
        return redirect(url_for('vehicle.add_vehicle'))

    show_dashboard_tour = request.args.get('tutorial_completed') == '1' and not current_user.completed_tutorials.get('dashboard_tour')

    # 軽いデータのみ取得 (祝日)
    # リマインダー、サーキットサマリー、にゃんぷっぷー、イベントはHTMXで取得するため除外
    holidays_json = services.get_holidays_json()

    # --- レイアウト設定 ---
    dashboard_layout = current_user.dashboard_layout
    
    # 初回ユーザーまたはレイアウト未設定の場合のデフォルト
    if dashboard_layout is None:
        dashboard_layout = ALL_AVAILABLE_WIDGETS.copy()
    
    # 非表示(Inactive)ウィジェットの計算
    active_widgets = [w for w in dashboard_layout if w in ALL_AVAILABLE_WIDGETS]
    inactive_widgets = [w for w in ALL_AVAILABLE_WIDGETS if w not in active_widgets]

    # パラメータの維持
    period = request.args.get('period', 'all')
    start_date_str = request.args.get('start_date', '')
    end_date_str = request.args.get('end_date', '')
    
    motorcycles_public = [m for m in user_motorcycles_all if not m.is_racer]

    # ▼▼▼ Beta UI / 通常UI でテンプレートを切り替え ▼▼▼
    template_name = 'dashboard_beta.html' if use_beta else 'dashboard.html'
    # ▲▲▲ テンプレート切替ここまで ▲▲▲

    return render_template(
        template_name,
        motorcycles=user_motorcycles_all,
        motorcycles_public=motorcycles_public,
        pending_touring_logs=pending_touring_logs,
        # upcoming_reminders=[], # HTMX化
        # dashboard_events=[],   # HTMX化
        selected_timeline_vehicle_id=request.args.get('timeline_vehicle_id', 'all'),
        selected_stats_vehicle_id=request.args.get('stats_vehicle_id', type=int),
        holidays_json=holidays_json,
        period=period,
        start_date_str=start_date_str,
        end_date_str=end_date_str,
        current_date_str=datetime.now(ZoneInfo("Asia/Tokyo")).date().isoformat(),
        dashboard_layout=active_widgets,
        inactive_widgets=inactive_widgets,
        # circuit_stats={},      # HTMX化
        format_seconds_to_time=format_seconds_to_time,
        start_initial_tutorial=start_initial_tutorial,
        show_dashboard_tour=show_dashboard_tour,
        # nyanpuppu_advice=None  # HTMX化
    )


# ▼▼▼ にゃんぷっぷーウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/nyanpuppu')
@login_required
def dashboard_nyanpuppu_widget():
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).all()
    # 重い処理: DBクエリが走る可能性あり
    nyanpuppu_advice = services.get_nyanpuppu_advice(current_user, user_motorcycles_all)
    return render_template('dashboard/_nyanpuppu_widget.html', nyanpuppu_advice=nyanpuppu_advice)


# ▼▼▼ リマインダーウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/reminders')
@login_required
def dashboard_reminders_widget():
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).all()
    # 重い処理: 距離計算など
    upcoming_reminders = services.get_upcoming_reminders(user_motorcycles_all, current_user.id)
    return render_template('dashboard/_reminders_widget.html', upcoming_reminders=upcoming_reminders)


# ▼▼▼ イベントウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/events')
@login_required
def dashboard_events_widget():
    now_utc = datetime.now(timezone.utc)
    dashboard_events = Event.query.outerjoin(EventParticipant).filter(
        or_(
            Event.user_id == current_user.id,  # 主催
            and_(
                EventParticipant.user_id == current_user.id,  # 参加者として紐付いている
                EventParticipant.status.in_([ParticipationStatus.ATTENDING, ParticipationStatus.TENTATIVE]) # 参加 or 保留
            )
        ),
        Event.start_datetime >= now_utc
    ).order_by(Event.start_datetime.asc()).distinct().all()
    
    return render_template('dashboard/_events_widget.html', dashboard_events=dashboard_events)


# ▼▼▼ サーキットウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/circuit')
@login_required
def dashboard_circuit_widget():
    # 重い処理: 集計クエリ
    circuit_stats = services.get_circuit_activity_for_dashboard(current_user.id)
    return render_template(
        'dashboard/_circuit_widget.html', 
        circuit_stats=circuit_stats,
        format_seconds_to_time=format_seconds_to_time
    )


# ▼▼▼ 統計ウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/stats')
@login_required
def dashboard_stats_widget():
    period, start_date, end_date = parse_period_from_request(request)
    selected_stats_vehicle_id = request.args.get('stats_vehicle_id', type=int)
    selected_timeline_vehicle_id = request.args.get('timeline_vehicle_id', 'all')

    # 必要なデータを再取得
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).order_by(
        Motorcycle.is_default.desc(), Motorcycle.name).all()
    motorcycles_public = [m for m in user_motorcycles_all if not m.is_racer]
    user_motorcycle_ids_public = [m.id for m in motorcycles_public]

    target_vehicle_for_stats = next((m for m in user_motorcycles_all if m.id == selected_stats_vehicle_id), None)

    # 重い処理: 統計計算
    dashboard_stats = services.get_dashboard_stats(
        user_motorcycles_all=user_motorcycles_all,
        user_motorcycle_ids_public=user_motorcycle_ids_public,
        target_vehicle_for_stats=target_vehicle_for_stats,
        start_date=start_date,
        end_date=end_date,
        show_cost=current_user.show_cost_in_dashboard
    )

    return render_template(
        'dashboard/_stats_widget.html',
        dashboard_stats=dashboard_stats,
        motorcycles=user_motorcycles_all,
        selected_stats_vehicle_id=selected_stats_vehicle_id,
        selected_timeline_vehicle_id=selected_timeline_vehicle_id,
        period=period,
        start_date_str=request.args.get('start_date', ''),
        end_date_str=request.args.get('end_date', ''),
        current_date_str=datetime.now(ZoneInfo("Asia/Tokyo")).date().isoformat()
    )


# ▼▼▼ タイムラインウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/timeline')
@login_required
def dashboard_timeline_widget():
    period, start_date, end_date = parse_period_from_request(request)
    selected_timeline_vehicle_id = request.args.get('timeline_vehicle_id', 'all')
    selected_stats_vehicle_id = request.args.get('stats_vehicle_id', '')

    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).order_by(
        Motorcycle.is_default.desc(), Motorcycle.name).all()
    motorcycles_public = [m for m in user_motorcycles_all if not m.is_racer]
    motorcycles_racer = [m for m in user_motorcycles_all if m.is_racer]
    user_motorcycle_ids_public = [m.id for m in motorcycles_public]
    user_motorcycle_ids_all = [m.id for m in user_motorcycles_all]

    # 給油は公道車のみ、整備はレーサー含む全車両を対象にする
    fuel_target_ids = []
    maint_target_ids = []
    if selected_timeline_vehicle_id == 'all':
        fuel_target_ids = user_motorcycle_ids_public
        maint_target_ids = user_motorcycle_ids_all
    else:
        try:
            vehicle_id_int = int(selected_timeline_vehicle_id)
            selected_vehicle = next((m for m in user_motorcycles_all if m.id == vehicle_id_int), None)
            if selected_vehicle is None:
                # 不正なID: すべてにフォールバック
                fuel_target_ids = user_motorcycle_ids_public
                maint_target_ids = user_motorcycle_ids_all
                selected_timeline_vehicle_id = 'all'
            elif selected_vehicle.is_racer:
                # レーサー個別選択: 整備のみ
                fuel_target_ids = []
                maint_target_ids = [vehicle_id_int]
            else:
                # 公道車個別選択: 給油+整備
                fuel_target_ids = [vehicle_id_int]
                maint_target_ids = [vehicle_id_int]
        except (ValueError, TypeError):
            fuel_target_ids = user_motorcycle_ids_public
            maint_target_ids = user_motorcycle_ids_all
            selected_timeline_vehicle_id = 'all'

    # 重い処理: タイムライン取得
    timeline_events = services.get_timeline_events(
        fuel_motorcycle_ids=fuel_target_ids,
        maint_motorcycle_ids=maint_target_ids,
        start_date=start_date,
        end_date=end_date
    )

    return render_template(
        'dashboard/_timeline_widget.html',
        timeline_events=timeline_events,
        motorcycles_public=motorcycles_public,
        motorcycles_racer=motorcycles_racer,
        selected_timeline_vehicle_id=selected_timeline_vehicle_id,
        selected_stats_vehicle_id=selected_stats_vehicle_id,
        period=period,
        start_date_str=request.args.get('start_date', ''),
        end_date_str=request.args.get('end_date', '')
    )


# ▼▼▼ 車両リストウィジェット専用ルート (HTMX用) ▼▼▼
@main_bp.route('/dashboard/widgets/vehicles')
@login_required
def dashboard_vehicles_widget():
    # ウィジェット表示に必要なデータを再取得
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).order_by(
        Motorcycle.is_default.desc(), Motorcycle.name).all()
    
    # 重い処理: 最新ログ情報の計算
    latest_log_info = services.get_latest_log_info_for_vehicles(user_motorcycles_all)

    return render_template(
        'dashboard/_vehicles_widget.html',
        motorcycles=user_motorcycles_all,
        latest_log_info=latest_log_info
    )


@main_bp.route('/api/dashboard/events')
@login_required
def dashboard_events_api():
    from datetime import date
    start_date_str = request.args.get('start')
    end_date_str = request.args.get('end')
    start_date = None
    end_date = None
    try:
        if start_date_str:
            start_date = date.fromisoformat(start_date_str[:10])
        if end_date_str:
            end_date = date.fromisoformat(end_date_str[:10])
    except (ValueError, TypeError):
        pass  # パラメータが不正な場合は全件取得にフォールバック

    calendar_events = services.get_calendar_events_for_user(current_user, start_date=start_date, end_date=end_date)
    
    return jsonify(calendar_events)


@main_bp.route('/terms_of_service')
def terms_of_service():
    return render_template('legal/terms_of_service.html', title="利用規約")


@main_bp.route('/privacy_policy')
def privacy_policy():
    return render_template('legal/privacy_policy.html', title="プライバシーポリシー")


@main_bp.route('/misskey_redirect/<note_id>')
@login_required
def misskey_redirect(note_id):
    """Misskeyのノートへリダイレクトする"""
    # セキュリティ対策: note_id が英数字のみであることを検証
    import re
    if not re.match(r'^[a-zA-Z0-9]+$', note_id):
        from flask import abort
        abort(400)
    misskey_instance_url = current_app.config.get('MISSKEY_INSTANCE_URL', 'https://misskey.io')
    return redirect(f"{misskey_instance_url}/notes/{note_id}")


@main_bp.route('/api/dashboard/nyanpuppu')
@login_required
def get_nyanpuppu_advice_api():
    """にゃんぷっぷーのアドバイスをJSONで返すAPI"""
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).all()
    advice_data = services.get_nyanpuppu_advice(current_user, user_motorcycles_all)
    
    if advice_data:
        return jsonify(advice_data)
    else:
        return jsonify({'error': 'No advice available'}), 404


@main_bp.route('/dashboard/toggle-cost-display', methods=['POST'])
@login_required
def toggle_dashboard_cost_display():
    """ダッシュボードのコスト表示設定を切り替える"""
    try:
        current_user.show_cost_in_dashboard = not current_user.show_cost_in_dashboard
        db.session.commit()
        return jsonify({
            'status': 'success',
            'message': 'Display setting updated.',
            'show_cost': current_user.show_cost_in_dashboard
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error toggling cost display for user {current_user.id}: {e}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Could not update setting'}), 500


@main_bp.route('/dashboard/save_layout', methods=['POST'])
@login_required
def save_dashboard_layout():
    """ダッシュボードのウィジェットの並び順を保存する"""
    new_layout = request.json.get('layout')

    if not isinstance(new_layout, list) or not all(isinstance(item, str) for item in new_layout):
        return jsonify({'status': 'error', 'message': 'Invalid layout data'}), 400

    try:
        current_user.dashboard_layout = new_layout
        db.session.commit()
        return jsonify({'status': 'success', 'message': 'Layout saved successfully'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error saving dashboard layout for user {current_user.id}: {e}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Could not save layout to the database'}), 500


@main_bp.route('/dashboard/toggle-beta-ui', methods=['POST'])
@login_required
def toggle_beta_ui():
    """Beta UIのON/OFFを切り替える"""
    try:
        current_user.use_beta_ui = not current_user.use_beta_ui
        db.session.commit()
        flash('UIを切り替えました。' if current_user.use_beta_ui else '通常UIに戻しました。', 'success')
        return redirect(url_for('main.dashboard'))
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error toggling beta UI for user {current_user.id}: {e}", exc_info=True)
        flash('UIの切り替えに失敗しました。', 'danger')
        return redirect(url_for('main.dashboard'))


@main_bp.route('/api/tutorial/complete', methods=['POST'])
@login_required
def complete_tutorial():
    """指定されたキーのチュートリアルを完了としてマークするAPI"""
    data = request.get_json()
    tutorial_key = data.get('key')

    if not tutorial_key:
        return jsonify({'status': 'error', 'message': 'Tutorial key is missing.'}), 400

    try:
        from sqlalchemy.orm.attributes import flag_modified
        
        completed = current_user.completed_tutorials or {}
        
        if completed.get(tutorial_key) is not True:
            completed[tutorial_key] = True
            
            current_user.completed_tutorials = completed
            flag_modified(current_user, "completed_tutorials")
            
            db.session.add(current_user)
            db.session.commit()
            
        return jsonify({'status': 'success', 'message': f"Tutorial '{tutorial_key}' marked as complete."})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error completing tutorial '{tutorial_key}' for user {current_user.id}: {e}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Could not update tutorial status.'}), 500


@main_bp.route('/dashboard/lite')
@login_required
def dashboard_lite():
    """軽量モードのダッシュボード"""
    # ユーザーの車両リストを取得
    user_motorcycles_all = Motorcycle.query.filter_by(user_id=current_user.id, is_archived=False).order_by(
        Motorcycle.is_default.desc(), Motorcycle.name).all()
    
    # デフォルト車両を特定 (リストの先頭は is_default=True のはず)
    default_vehicle = user_motorcycles_all[0] if user_motorcycles_all else None

    return render_template('dashboard_lite.html', 
                           title="軽量ダッシュボード",
                           default_vehicle=default_vehicle,
                           pending_touring_logs=get_pending_touring_logs(),
                           user_motorcycles_all=user_motorcycles_all)


# ▼▼▼ HTMX用コンポーネントAPI群 ▼▼▼

@main_bp.route('/api/components/nav_functions')
@login_required
def nav_functions_api():
    """ナビゲーションバーの「機能」ドロップダウンの中身を遅延ロードして返す"""
    # テンプレートを直接レンダリング (g.user_motorcyclesはここで自動的に評価されます)
    return render_template('components/_nav_functions.html')


@main_bp.route('/api/components/nav_garage')
@login_required
def nav_garage_api():
    """ナビゲーションバーの「マイガレージ」メガメニューの中身を遅延ロードして返す"""
    return render_template('components/_nav_garage.html')


@main_bp.route('/api/components/quick_actions')
@login_required
def quick_actions_api():
    """画面右下の「クイックアクション(+ボタン)」を遅延ロードして返す"""
    return render_template('components/_quick_actions.html')
