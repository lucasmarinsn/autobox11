"""
Decorator utility module
Contains decorators for authentication, authorization, logging, and error handling
"""
import functools
import logging
from typing import Callable, Any, List, Union
import time
from flask import jsonify, flash, request, session, redirect, url_for, abort, g
from app.utils.database import DatabaseError, ValidationError
from app.models.user import ROLE_PERMISSIONS, normalize_role


def handle_database_errors(func: Callable) -> Callable:
    """Database error handling decorator — never returns None."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from werkzeug.exceptions import HTTPException

        logger = logging.getLogger(func.__module__)
        try:
            return func(*args, **kwargs)
        except HTTPException:
            raise
        except DatabaseError:
            logger.exception("Erro de banco em %s", func.__name__)
            return _safe_error_response(
                'Não foi possível concluir a operação',
                category='error',
                status_code=500,
            )
        except ValidationError:
            logger.exception("Erro de validação em %s", func.__name__)
            return _safe_error_response(
                'Dados inválidos. Verifique as informações e tente novamente.',
                category='warning',
                status_code=400,
            )
        except Exception:
            logger.exception("Erro inesperado em %s", func.__name__)
            return _safe_error_response(
                'Não foi possível concluir a operação',
                category='error',
                status_code=500,
            )

    return wrapper


def _trusted_redirect_hosts() -> set:
    """Hosts allowed for same-origin redirects.

    Includes ``request.host`` (ProxyFix only applies when TRUST_PROXY=true, so
    X-Forwarded-Host is ignored by default) and the configured APP_BASE_URL host.
    """
    from urllib.parse import urlparse
    from flask import current_app

    hosts = set()
    if request.host:
        hosts.add(request.host.lower())
    app_base = (current_app.config.get('APP_BASE_URL') or '').strip()
    if app_base:
        base_host = urlparse(app_base).netloc
        if base_host:
            hosts.add(base_host.lower())
    return hosts


def _is_safe_internal_redirect(url: str) -> bool:
    """Allow only relative same-site paths or absolute URLs on trusted hosts."""
    if not url or not isinstance(url, str):
        return False
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme and parsed.scheme not in ('http', 'https'):
        return False
    # Relative URL: must be a path on this app (no protocol-relative //evil)
    if url.startswith('//'):
        return False
    if parsed.netloc:
        return parsed.netloc.lower() in _trusted_redirect_hosts()
    return url.startswith('/')


def _safe_error_response(message: str, *, category: str, status_code: int):
    """Return a JSON error or a safe redirect without leaking internals."""
    from app.middleware.tenant import wants_json_response

    if wants_json_response():
        return jsonify({'error': 'Não foi possível concluir a operação'}), status_code

    flash(message, category)
    referrer = request.referrer
    if referrer and _is_safe_internal_redirect(referrer):
        return redirect(referrer)
    if session.get('logged_in'):
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('main.index'))


def log_function_call(func: Callable) -> Callable:
    """Function call logging decorator"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        logger = logging.getLogger(func.__module__)
        start_time = time.time()

        logger.debug(f"Calling {func.__name__}")

        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time
            logger.debug(f"{func.__name__} completed in {execution_time:.3f}s")
            return result
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"{func.__name__} failed in {execution_time:.3f}s: {e}")
            raise

    return wrapper


def require_json(func: Callable) -> Callable:
    """Require JSON request decorator"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if not request.is_json:
            return jsonify({'error': 'Request must be JSON'}), 400
        return func(*args, **kwargs)

    return wrapper


def validate_form_data(validation_func: Callable) -> Callable:
    """Form data validation decorator"""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            form_data = request.form.to_dict()
            validation_result = validation_func(form_data)
            if not validation_result.is_valid:
                for error in validation_result.get_errors():
                    flash(error, 'error')
                return None
            return func(*args, **kwargs)
        return wrapper
    return decorator


def cache_result(timeout: int = 300) -> Callable:
    """Simple in-memory cache decorator"""
    def decorator(func: Callable) -> Callable:
        cache = {}

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            cache_key = f"{func.__name__}:{str(args)}:{str(kwargs)}"
            current_time = time.time()

            if cache_key in cache:
                cached_time, cached_result = cache[cache_key]
                if current_time - cached_time < timeout:
                    return cached_result
                else:
                    del cache[cache_key]

            result = func(*args, **kwargs)
            cache[cache_key] = (current_time, result)
            return result

        return wrapper
    return decorator


def retry_on_failure(max_retries: int = 3, delay: float = 1.0) -> Callable:
    """Retry on database failure decorator"""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except DatabaseError as e:
                    last_exception = e
                    if attempt < max_retries:
                        logging.warning(f"{func.__name__} attempt {attempt + 1} failed: {e}")
                        time.sleep(delay)
                    else:
                        logging.error(f"{func.__name__} failed after {max_retries} retries")
                        raise last_exception
                except Exception as e:
                    raise e

            raise last_exception

        return wrapper
    return decorator


def measure_performance(func: Callable) -> Callable:
    """Performance measurement decorator"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        start_memory = get_memory_usage()

        try:
            result = func(*args, **kwargs)
            return result
        finally:
            end_time = time.time()
            end_memory = get_memory_usage()

            execution_time = end_time - start_time
            memory_diff = end_memory - start_memory

            logger = logging.getLogger(func.__module__)
            logger.info(f"Performance - {func.__name__}: "
                       f"time={execution_time:.3f}s, "
                       f"memory={memory_diff:.2f}MB")

    return wrapper


def get_memory_usage() -> float:
    """Get current memory usage in MB"""
    try:
        import psutil
        process = psutil.Process()
        return process.memory_info().rss / 1024 / 1024
    except ImportError:
        return 0.0


def validate_pagination(func: Callable) -> Callable:
    """Pagination parameter validation decorator"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)

        if page < 1:
            page = 1
        if per_page < 1 or per_page > 100:
            per_page = 10

        kwargs['page'] = page
        kwargs['per_page'] = per_page

        return func(*args, **kwargs)

    return wrapper


def login_required(func: Callable) -> Callable:
    """Require an active user reloaded from storage."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from app.middleware.tenant import reload_authorization_context, wants_json_response
        if not reload_authorization_context(require_tenant=False):
            if wants_json_response():
                return jsonify({'error': 'Autenticação necessária'}), 401
            flash('Entre para acessar esta página', 'warning')
            return redirect(url_for('auth.login'))
        return func(*args, **kwargs)

    return wrapper


def tenant_required(func: Callable) -> Callable:
    """
    Tenant context required decorator.
    Ensures g.current_tenant_id is set before proceeding.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from app.middleware.tenant import reload_authorization_context, wants_json_response

        had_tenant = session.get('current_tenant_id') is not None
        if not reload_authorization_context(require_tenant=True):
            if not session.get('logged_in'):
                if wants_json_response():
                    return jsonify({'error': 'Autenticação necessária'}), 401
                flash('Entre para acessar esta página', 'warning')
                return redirect(url_for('auth.login'))
            if had_tenant:
                if wants_json_response():
                    return jsonify({'error': 'Acesso negado'}), 403
                abort(403)
            if wants_json_response():
                return jsonify({'error': 'Nenhuma oficina selecionada'}), 403
            flash('Selecione uma oficina primeiro', 'warning')
            return redirect(url_for('auth.select_tenant'))

        return func(*args, **kwargs)

    return wrapper


def permission_required(permission: str) -> Callable:
    """Require a permission from the active persisted membership role."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            from app.middleware.tenant import reload_authorization_context, wants_json_response

            had_tenant = session.get('current_tenant_id') is not None
            if not reload_authorization_context(require_tenant=True):
                if not session.get('logged_in'):
                    if wants_json_response():
                        return jsonify({'error': 'Autenticação necessária'}), 401
                    flash('Entre para acessar esta página', 'warning')
                    return redirect(url_for('auth.login'))
                if not had_tenant:
                    if wants_json_response():
                        return jsonify({'error': 'Nenhuma oficina selecionada'}), 403
                    flash('Selecione uma oficina primeiro', 'warning')
                    return redirect(url_for('auth.select_tenant'))
                if wants_json_response():
                    return jsonify({'error': 'Acesso negado'}), 403
                abort(403)

            membership = g.current_membership
            role = normalize_role(membership.role) if membership else None
            if role not in ROLE_PERMISSIONS:
                logging.warning(
                    "Permission denied: user %s has invalid role '%s' in tenant %s",
                    g.current_user.user_id,
                    getattr(membership, 'role', None),
                    g.current_tenant_id,
                )
                if wants_json_response():
                    return jsonify({'error': 'Permissão insuficiente'}), 403
                flash('Você não tem permissão para acessar esta página', 'error')
                abort(403)

            allowed_permissions = ROLE_PERMISSIONS.get(role, ())
            if permission not in allowed_permissions:
                logging.warning(
                    "Permission denied: user %s role '%s' lacks '%s' in tenant %s",
                    g.current_user.user_id,
                    role,
                    permission,
                    g.current_tenant_id,
                )
                if wants_json_response():
                    return jsonify({'error': 'Permissão insuficiente'}), 403
                flash('Você não tem permissão para acessar esta página', 'error')
                abort(403)

            return func(*args, **kwargs)

        return wrapper
    return decorator


def role_required(*roles: str) -> Callable:
    """Require one of the active persisted membership roles."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            from app.middleware.tenant import reload_authorization_context

            if not reload_authorization_context(require_tenant=True):
                if not session.get('logged_in'):
                    flash('Entre para acessar esta página', 'warning')
                    return redirect(url_for('auth.login'))
                abort(403)
            if g.current_membership.role not in roles:
                abort(403)
            return func(*args, **kwargs)

        return wrapper
    return decorator


def admin_required(func: Callable) -> Callable:
    """Require an active owner or administrator membership."""
    return role_required('owner', 'admin')(func)


def technician_required(func: Callable) -> Callable:
    """Require an active technical-or-higher membership."""
    return role_required('owner', 'admin', 'manager', 'technician')(func)
