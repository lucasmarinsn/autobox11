"""
Input Validation Utilities
"""
import re
from datetime import datetime, date
from typing import Optional, Any
import html


def validate_email(email: str) -> bool:
    """
    Validate email format.

    Args:
        email: Email address

    Returns:
        Whether the email is valid
    """
    if not email or not isinstance(email, str):
        return False

    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email.strip()))


def digits_only(value: str) -> str:
    """Keep only ASCII digits from a string."""
    if not value or not isinstance(value, str):
        return ""
    return re.sub(r"\D", "", value)


def normalize_whatsapp(phone: str) -> str:
    """Normalize Brazilian WhatsApp/phone to digits only."""
    return digits_only(phone)


def validate_phone(phone: str) -> bool:
    """
    Validate phone number format.

    Args:
        phone: Phone number

    Returns:
        Whether the phone number is valid
    """
    if not phone or not isinstance(phone, str):
        return False

    clean_phone = normalize_whatsapp(phone)

    # Brazilian landline (10) or mobile (11), also accepts legacy 10-digit fixtures
    pattern = r'^\d{10,11}$'
    return bool(re.match(pattern, clean_phone))


def validate_cpf(cpf: str) -> bool:
    """Validate Brazilian CPF checksum (accepts masked or raw digits)."""
    digits = digits_only(cpf)
    if len(digits) != 11 or digits == digits[0] * 11:
        return False

    total = sum(int(digits[i]) * (10 - i) for i in range(9))
    check1 = (total * 10 % 11) % 10
    if check1 != int(digits[9]):
        return False

    total = sum(int(digits[i]) * (11 - i) for i in range(10))
    check2 = (total * 10 % 11) % 10
    return check2 == int(digits[10])


def validate_cnpj(cnpj: str) -> bool:
    """Validate Brazilian CNPJ checksum (accepts masked or raw digits)."""
    digits = digits_only(cnpj)
    if len(digits) != 14 or digits == digits[0] * 14:
        return False

    weights1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    weights2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]

    total = sum(int(digits[i]) * weights1[i] for i in range(12))
    remainder = total % 11
    check1 = 0 if remainder < 2 else 11 - remainder
    if check1 != int(digits[12]):
        return False

    total = sum(int(digits[i]) * weights2[i] for i in range(13))
    remainder = total % 11
    check2 = 0 if remainder < 2 else 11 - remainder
    return check2 == int(digits[13])


def normalize_plate(plate: str) -> str:
    """Normalize Brazilian plate to uppercase alphanumeric characters."""
    if not plate or not isinstance(plate, str):
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", plate).upper()


def validate_plate(plate: str) -> bool:
    """
    Validate common Brazilian plates (pre-Mercosul ABC1234 or Mercosul ABC1D23).
    """
    normalized = normalize_plate(plate)
    if not normalized:
        return False
    legacy = re.fullmatch(r"[A-Z]{3}\d{4}", normalized)
    mercosul = re.fullmatch(r"[A-Z]{3}\d[A-Z]\d{2}", normalized)
    return bool(legacy or mercosul)

def validate_date(date_str: str, format_str: str = '%Y-%m-%d') -> bool:
    """
    Validate date format.

    Args:
        date_str: Date string
        format_str: Date format

    Returns:
        Whether the date is valid
    """
    if not date_str or not isinstance(date_str, str):
        return False

    try:
        datetime.strptime(date_str.strip(), format_str)
        return True
    except ValueError:
        return False


def validate_positive_number(value: Any) -> bool:
    """
    Validate positive number.

    Args:
        value: Numeric value

    Returns:
        Whether the value is a positive number
    """
    try:
        num = float(value)
        return num > 0
    except (ValueError, TypeError):
        return False


def validate_positive_integer(value: Any) -> bool:
    """
    Validate positive integer.

    Args:
        value: Numeric value

    Returns:
        Whether the value is a positive integer
    """
    try:
        num = int(value)
        return num > 0
    except (ValueError, TypeError):
        return False


def validate_string_length(text: str, min_length: int = 1, max_length: int = 255) -> bool:
    """
    Validate string length.

    Args:
        text: Text string
        min_length: Minimum length
        max_length: Maximum length

    Returns:
        Whether the length is within the valid range
    """
    if not isinstance(text, str):
        return False

    length = len(text.strip())
    return min_length <= length <= max_length


def sanitize_input(value: Any) -> str:
    """
    Sanitize input data.

    Args:
        value: Input value

    Returns:
        Sanitized string
    """
    if value is None:
        return ""

    # Convert to string
    text = str(value)

    # HTML escape
    text = html.escape(text)

    # Remove excess whitespace
    text = re.sub(r'\s+', ' ', text).strip()

    return text


def validate_name(name: str) -> bool:
    """
    Validate person name format (supports common Latin accented characters).

    Args:
        name: Name string

    Returns:
        Whether the name is valid
    """
    if not name or not isinstance(name, str):
        return False

    pattern = r"^[A-Za-zÀ-ÿ\s\-']{1,80}$"
    return bool(re.match(pattern, name.strip()))


def validate_company_name(name: str) -> bool:
    """Validate Brazilian company / trade name (letters, digits, Ltda, etc.)."""
    if not name or not isinstance(name, str):
        return False
    pattern = r"^[A-Za-zÀ-ÿ0-9\s\-.'&/()]{2,120}$"
    return bool(re.match(pattern, name.strip()))

def validate_service_part_name(name: str) -> bool:
    """
    Validate service or part name.

    Args:
        name: Name string

    Returns:
        Whether the name is valid
    """
    if not name or not isinstance(name, str):
        return False

    # Service/part names can contain letters, numbers, spaces, hyphens, and parentheses
    pattern = r"^[a-zA-Z0-9\s\-()]{1,100}$"
    return bool(re.match(pattern, name.strip()))


def validate_cost(cost: Any) -> bool:
    """
    Validate cost/price.

    Args:
        cost: Cost value

    Returns:
        Whether the cost is valid
    """
    try:
        value = float(cost)
        # Cost should be non-negative and not exceed a reasonable upper limit
        return 0 <= value <= 999999.99
    except (ValueError, TypeError):
        return False


def validate_quantity(quantity: Any) -> bool:
    """
    Validate quantity.

    Args:
        quantity: Quantity value

    Returns:
        Whether the quantity is valid
    """
    try:
        value = int(quantity)
        # Quantity should be a positive integer and not exceed a reasonable upper limit
        return 1 <= value <= 1000
    except (ValueError, TypeError):
        return False


def validate_date_not_past(date_str: str, format_str: str = '%Y-%m-%d') -> bool:
    """
    Validate that the date is not in the past.

    Args:
        date_str: Date string
        format_str: Date format

    Returns:
        Whether the date is valid (not in the past)
    """
    if not validate_date(date_str, format_str):
        return False

    try:
        input_date = datetime.strptime(date_str.strip(), format_str).date()
        return input_date >= date.today()
    except ValueError:
        return False


class ValidationResult:
    """Validation result container"""

    def __init__(self):
        self.is_valid = True
        self.errors = []

    def add_error(self, field: str, message: str):
        """Add an error"""
        self.is_valid = False
        self.errors.append(f"{field}: {message}")

    def get_errors(self) -> list:
        """Get the list of errors"""
        return self.errors


def validate_customer_data(data: dict) -> ValidationResult:
    """
    Validate customer data (PF/PJ with Brazilian document rules when typed).

    Args:
        data: Customer data dictionary

    Returns:
        Validation result
    """
    result = ValidationResult()

    person_type = (data.get('person_type') or 'pf').strip().lower()
    if person_type not in ('pf', 'pj'):
        result.add_error('person_type', 'Informe PF ou PJ')
        person_type = 'pf'

    family_name = data.get('family_name', '')
    if not family_name or not family_name.strip():
        label = 'Razão social' if person_type == 'pj' else 'Sobrenome'
        result.add_error('family_name', f'{label} é obrigatório')
    elif person_type == 'pj':
        if not validate_company_name(family_name):
            result.add_error('family_name', 'Razão social inválida')
    elif not validate_name(family_name):
        result.add_error('family_name', 'Sobrenome inválido')

    first_name = data.get('first_name', '')
    if first_name:
        if person_type == 'pj':
            if not validate_company_name(first_name):
                result.add_error('first_name', 'Nome fantasia inválido')
        elif not validate_name(first_name):
            result.add_error('first_name', 'Nome inválido')

    email = data.get('email', '')
    if not email or not email.strip():
        result.add_error('email', 'E-mail é obrigatório')
    elif not validate_email(email):
        result.add_error('email', 'E-mail inválido')

    phone = data.get('phone', '')
    if not phone or not phone.strip():
        result.add_error('phone', 'Telefone é obrigatório')
    elif not validate_phone(phone):
        result.add_error('phone', 'Telefone inválido')

    whatsapp = data.get('whatsapp', '')
    if whatsapp and not validate_phone(whatsapp):
        result.add_error('whatsapp', 'WhatsApp inválido')

    # Document required when person_type is explicitly provided in the payload
    document = data.get('document', '')
    requires_document = 'person_type' in data or bool(document)
    if requires_document:
        if not document or not str(document).strip():
            result.add_error('document', 'CPF/CNPJ é obrigatório')
        elif person_type == 'pj':
            if not validate_cnpj(document):
                result.add_error('document', 'CNPJ inválido')
        elif not validate_cpf(document):
            result.add_error('document', 'CPF inválido')

    return result


def validate_vehicle_data(data: dict) -> ValidationResult:
    """Validate vehicle payload for Brazilian workshop registration."""
    result = ValidationResult()

    plate = data.get('plate', '')
    if not plate or not str(plate).strip():
        result.add_error('plate', 'Placa é obrigatória')
    elif not validate_plate(plate):
        result.add_error('plate', 'Placa inválida')

    make = data.get('make', '')
    if not make or not str(make).strip():
        result.add_error('make', 'Marca é obrigatória')
    elif not validate_string_length(str(make), 1, 50):
        result.add_error('make', 'Marca inválida')

    model = data.get('model', '')
    if not model or not str(model).strip():
        result.add_error('model', 'Modelo é obrigatório')
    elif not validate_string_length(str(model), 1, 50):
        result.add_error('model', 'Modelo inválido')

    year = data.get('year')
    if year not in (None, ''):
        try:
            year_int = int(year)
            if year_int < 1950 or year_int > 2100:
                result.add_error('year', 'Ano inválido')
        except (TypeError, ValueError):
            result.add_error('year', 'Ano inválido')

    mileage = data.get('mileage')
    if mileage not in (None, ''):
        try:
            mileage_int = int(mileage)
            if mileage_int < 0 or mileage_int > 9_999_999:
                result.add_error('mileage', 'Quilometragem inválida')
        except (TypeError, ValueError):
            result.add_error('mileage', 'Quilometragem inválida')

    color = data.get('color', '')
    if color and not validate_string_length(str(color), 1, 30):
        result.add_error('color', 'Cor inválida')

    notes = data.get('notes', '')
    if notes and len(str(notes)) > 2000:
        result.add_error('notes', 'Observações muito longas')

    return result

def validate_service_data(data: dict) -> ValidationResult:
    """
    Validate service data.

    Args:
        data: Service data dictionary

    Returns:
        Validation result
    """
    result = ValidationResult()

    # Validate service name
    service_name = data.get('service_name', '')
    if not service_name or not service_name.strip():
        result.add_error('service_name', 'Nome do serviço é obrigatório')
    elif not validate_service_part_name(service_name):
        result.add_error('service_name', 'Formato de nome do serviço inválido')

    # Validate cost
    cost = data.get('cost')
    if cost is None:
        result.add_error('cost', 'Custo é obrigatório')
    elif not validate_cost(cost):
        result.add_error('cost', 'O custo deve ser um número positivo válido')

    return result


def validate_part_data(data: dict) -> ValidationResult:
    """
    Validate part data.

    Args:
        data: Part data dictionary

    Returns:
        Validation result
    """
    result = ValidationResult()

    # Validate part name
    part_name = data.get('part_name', '')
    if not part_name or not part_name.strip():
        result.add_error('part_name', 'Nome da peça é obrigatório')
    elif not validate_service_part_name(part_name):
        result.add_error('part_name', 'Formato de nome da peça inválido')

    # Validate cost
    cost = data.get('cost')
    if cost is None:
        result.add_error('cost', 'Custo é obrigatório')
    elif not validate_cost(cost):
        result.add_error('cost', 'O custo deve ser um número positivo válido')

    return result
