"""
Vehicle Inspection Routes Blueprint
Checklist de vistoria de entrada com avarias e fotos
"""
import json
import os
import uuid
from datetime import datetime
from flask import (
    Blueprint,
    render_template,
    request,
    flash,
    redirect,
    url_for,
    jsonify,
    session,
    current_app,
    send_from_directory,
)
import logging
from werkzeug.utils import secure_filename
from app.models.inspection import VehicleInspection, InspectionPhoto
from app.models.vehicle import Vehicle
from app.models.work_order import WorkOrder
from app.extensions import db
from app.utils.decorators import (
    handle_database_errors,
    log_function_call,
    permission_required,
)
from app.utils.validators import sanitize_input, validate_positive_integer

inspection_bp = Blueprint('inspection', __name__)
logger = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_FILE_SIZE = 5 * 1024 * 1024


def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


@inspection_bp.route('/inspections')
@permission_required('manage_jobs')
@handle_database_errors
@log_function_call
def list_inspections():
    """Lista de inspeções realizadas"""
    try:
        inspections = VehicleInspection.find_all(order_by='created_at DESC')
        vehicles = {v.vehicle_id: v for v in Vehicle.find_all()}
        return render_template('inspection/list.html',
                             inspections=inspections,
                             vehicles=vehicles)
    except Exception as e:
        logger.error(f"Failed to list inspections: {e}")
        flash('Não foi possível carregar as inspeções', 'error')
        return render_template('inspection/list.html',
                             inspections=[],
                             vehicles={})


@inspection_bp.route('/inspections/new', methods=['GET', 'POST'])
@permission_required('manage_jobs')
@handle_database_errors
@log_function_call
def new_inspection():
    """Nova inspeção de veículo"""
    if request.method == 'POST':
        try:
            vehicle_id = request.form.get('vehicle_id', type=int)
            work_order_id = request.form.get('work_order_id', type=int)
            current_km = request.form.get('current_km', type=int)
            fuel_level = sanitize_input(request.form.get('fuel_level', ''))
            has_spare_tire = request.form.get('has_spare_tire') == 'on'
            has_jack = request.form.get('has_jack') == 'on'
            has_wheel_wrench = request.form.get('has_wheel_wrench') == 'on'
            has_triangle = request.form.get('has_triangle') == 'on'
            belongings_left = sanitize_input(request.form.get('belongings_left_in_car', ''))
            notes = sanitize_input(request.form.get('notes', ''))
            damages_json = request.form.get('damages_diagram', '{}')

            if not vehicle_id or not validate_positive_integer(vehicle_id):
                flash('Por favor, selecione um veículo válido', 'error')
                return redirect(url_for('inspection.new_inspection'))

            if not current_km or current_km < 0:
                flash('Por favor, informe a quilometragem atual', 'error')
                return redirect(url_for('inspection.new_inspection'))

            if not fuel_level:
                flash('Por favor, selecione o nível de combustível', 'error')
                return redirect(url_for('inspection.new_inspection'))

            inspection = VehicleInspection(
                vehicle_id=vehicle_id,
                work_order_id=work_order_id if work_order_id else None,
                inspector_user_id=session.get('user_id'),
                current_km=current_km,
                fuel_level=fuel_level,
                has_spare_tire=has_spare_tire,
                has_jack=has_jack,
                has_wheel_wrench=has_wheel_wrench,
                has_triangle=has_triangle,
                belongings_left_in_car=belongings_left if belongings_left else None,
                damages_diagram=damages_json,
                notes=notes if notes else None,
            )
            inspection.save()

            photos = request.files.getlist('photos')
            for photo_file in photos:
                if photo_file and photo_file.filename:
                    if allowed_file(photo_file.filename):
                        ext = photo_file.filename.rsplit('.', 1)[1].lower()
                        filename = f"{uuid.uuid4().hex}.{ext}"
                        upload_dir = os.path.join(
                            current_app.root_path,
                            'static',
                            'uploads',
                            'inspections'
                        )
                        os.makedirs(upload_dir, exist_ok=True)
                        photo_file.save(os.path.join(upload_dir, filename))

                        photo = InspectionPhoto(
                            inspection_id=inspection.inspection_id,
                            filename=filename,
                            original_filename=secure_filename(photo_file.filename),
                            caption=sanitize_input(
                                request.form.get(f'photo_caption_{photos.index(photo_file)}', '')
                            ) or None,
                        )
                        photo.save()

            flash('Inspeção realizada com sucesso!', 'success')
            return redirect(url_for('inspection.view_inspection',
                                  inspection_id=inspection.inspection_id))

        except Exception as e:
            logger.error(f"Failed to create inspection: {e}")
            flash('Falha ao criar inspeção. Tente novamente.', 'error')
            return redirect(url_for('inspection.new_inspection'))

    vehicles = Vehicle.find_all(order_by='plate ASC')
    work_orders = WorkOrder.find_all(order_by='work_order_id DESC')
    return render_template('inspection/new.html',
                         vehicles=vehicles,
                         work_orders=work_orders,
                         fuel_levels=VehicleInspection.FUEL_LEVELS,
                         fuel_labels=VehicleInspection.FUEL_LABELS)


@inspection_bp.route('/inspections/<int:inspection_id>')
@permission_required('manage_jobs')
@handle_database_errors
@log_function_call
def view_inspection(inspection_id):
    """Visualizar detalhes da inspeção"""
    try:
        inspection = VehicleInspection.find_by_id(inspection_id)
        if not inspection:
            flash('Inspeção não encontrada', 'error')
            return redirect(url_for('inspection.list_inspections'))

        vehicle = Vehicle.find_by_id(inspection.vehicle_id)
        return render_template('inspection/view.html',
                             inspection=inspection,
                             vehicle=vehicle)
    except Exception as e:
        logger.error(f"Failed to view inspection (ID: {inspection_id}): {e}")
        flash('Não foi possível carregar a inspeção', 'error')
        return redirect(url_for('inspection.list_inspections'))


@inspection_bp.route('/inspections/<int:inspection_id>/edit', methods=['GET', 'POST'])
@permission_required('manage_jobs')
@handle_database_errors
@log_function_call
def edit_inspection(inspection_id):
    """Editar inspeção existente"""
    try:
        inspection = VehicleInspection.find_by_id(inspection_id)
        if not inspection:
            flash('Inspeção não encontrada', 'error')
            return redirect(url_for('inspection.list_inspections'))

        if request.method == 'POST':
            inspection.current_km = request.form.get('current_km', type=int) or inspection.current_km
            inspection.fuel_level = sanitize_input(request.form.get('fuel_level', inspection.fuel_level))
            inspection.has_spare_tire = request.form.get('has_spare_tire') == 'on'
            inspection.has_jack = request.form.get('has_jack') == 'on'
            inspection.has_wheel_wrench = request.form.get('has_wheel_wrench') == 'on'
            inspection.has_triangle = request.form.get('has_triangle') == 'on'
            inspection.belongings_left_in_car = sanitize_input(
                request.form.get('belongings_left_in_car', '')
            ) or None
            inspection.damages_diagram = request.form.get('damages_diagram', '{}')
            inspection.notes = sanitize_input(request.form.get('notes', '')) or None
            inspection.update()

            photos = request.files.getlist('photos')
            for photo_file in photos:
                if photo_file and photo_file.filename:
                    if allowed_file(photo_file.filename):
                        ext = photo_file.filename.rsplit('.', 1)[1].lower()
                        filename = f"{uuid.uuid4().hex}.{ext}"
                        upload_dir = os.path.join(
                            current_app.root_path,
                            'static',
                            'uploads',
                            'inspections'
                        )
                        os.makedirs(upload_dir, exist_ok=True)
                        photo_file.save(os.path.join(upload_dir, filename))

                        photo = InspectionPhoto(
                            inspection_id=inspection.inspection_id,
                            filename=filename,
                            original_filename=secure_filename(photo_file.filename),
                        )
                        photo.save()

            flash('Inspeção atualizada com sucesso!', 'success')
            return redirect(url_for('inspection.view_inspection',
                                  inspection_id=inspection.inspection_id))

        vehicle = Vehicle.find_by_id(inspection.vehicle_id)
        return render_template('inspection/edit.html',
                             inspection=inspection,
                             vehicle=vehicle,
                             fuel_levels=VehicleInspection.FUEL_LEVELS,
                             fuel_labels=VehicleInspection.FUEL_LABELS)
    except Exception as e:
        logger.error(f"Failed to edit inspection (ID: {inspection_id}): {e}")
        flash('Não foi possível editar a inspeção', 'error')
        return redirect(url_for('inspection.list_inspections'))


@inspection_bp.route('/inspections/<int:inspection_id>/delete', methods=['POST'])
@permission_required('manage_jobs')
@handle_database_errors
@log_function_call
def delete_inspection(inspection_id):
    """Excluir inspeção"""
    try:
        inspection = VehicleInspection.find_by_id(inspection_id)
        if not inspection:
            flash('Inspeção não encontrada', 'error')
            return redirect(url_for('inspection.list_inspections'))

        for photo in inspection.photos:
            photo_path = os.path.join(
                current_app.root_path,
                'static',
                'uploads',
                'inspections',
                photo.filename
            )
            if os.path.exists(photo_path):
                os.remove(photo_path)

        inspection.delete()
        flash('Inspeção excluída com sucesso!', 'success')
        return redirect(url_for('inspection.list_inspections'))
    except Exception as e:
        logger.error(f"Failed to delete inspection (ID: {inspection_id}): {e}")
        flash('Não foi possível excluir a inspeção', 'error')
        return redirect(url_for('inspection.list_inspections'))


@inspection_bp.route('/inspections/<int:inspection_id>/photos/<int:photo_id>/delete', methods=['POST'])
@permission_required('manage_jobs')
@handle_database_errors
def delete_photo(inspection_id, photo_id):
    """Excluir foto da inspeção"""
    try:
        inspection = VehicleInspection.find_by_id(inspection_id)
        if not inspection:
            flash('Inspeção não encontrada', 'error')
            return redirect(url_for('inspection.list_inspections'))

        photo = InspectionPhoto.find_by_id(photo_id)
        if not photo or photo.inspection_id != inspection_id:
            flash('Foto não encontrada', 'error')
            return redirect(url_for('inspection.view_inspection',
                                  inspection_id=inspection_id))

        photo_path = os.path.join(
            current_app.root_path,
            'static',
            'uploads',
            'inspections',
            photo.filename
        )
        if os.path.exists(photo_path):
            os.remove(photo_path)

        photo.delete()
        flash('Foto excluída com sucesso!', 'success')
        return redirect(url_for('inspection.view_inspection',
                              inspection_id=inspection_id))
    except Exception as e:
        logger.error(f"Failed to delete photo: {e}")
        flash('Não foi possível excluir a foto', 'error')
        return redirect(url_for('inspection.view_inspection',
                              inspection_id=inspection_id))


@inspection_bp.route('/api/inspections', methods=['GET'])
@permission_required('manage_jobs')
@handle_database_errors
def api_list_inspections():
    """API: Listar inspeções"""
    try:
        inspections = VehicleInspection.find_all(order_by='created_at DESC')
        return jsonify([{
            'inspection_id': i.inspection_id,
            'vehicle_id': i.vehicle_id,
            'current_km': i.current_km,
            'fuel_level': i.fuel_level,
            'created_at': i.created_at.isoformat() if i.created_at else None,
            'photos_count': len(i.photos),
        } for i in inspections])
    except Exception as e:
        logger.error(f"Failed to list inspections API: {e}")
        return jsonify({'error': 'Failed to get inspections'}), 500


@inspection_bp.route('/api/inspections/<int:inspection_id>', methods=['GET'])
@permission_required('manage_jobs')
@handle_database_errors
def api_get_inspection(inspection_id):
    """API: Obter detalhes da inspeção"""
    try:
        inspection = VehicleInspection.find_by_id(inspection_id)
        if not inspection:
            return jsonify({'error': 'Inspection not found'}), 404

        return jsonify({
            'inspection_id': inspection.inspection_id,
            'vehicle_id': inspection.vehicle_id,
            'work_order_id': inspection.work_order_id,
            'current_km': inspection.current_km,
            'fuel_level': inspection.fuel_level,
            'has_spare_tire': inspection.has_spare_tire,
            'has_jack': inspection.has_jack,
            'has_wheel_wrench': inspection.has_wheel_wrench,
            'has_triangle': inspection.has_triangle,
            'belongings_left_in_car': inspection.belongings_left_in_car,
            'damages_diagram': inspection.damages_diagram,
            'notes': inspection.notes,
            'photos': [{
                'photo_id': p.photo_id,
                'filename': p.filename,
                'caption': p.caption,
                'taken_at': p.taken_at.isoformat() if p.taken_at else None,
            } for p in inspection.photos],
            'created_at': inspection.created_at.isoformat() if inspection.created_at else None,
        })
    except Exception as e:
        logger.error(f"Failed to get inspection API: {e}")
        return jsonify({'error': 'Failed to get inspection'}), 500
