"""Integration coverage for customers PF/PJ and vehicles (operational core Task 2)."""
from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.customer import Customer
from app.models.job import Job
from app.models.tenant import Tenant
from app.models.vehicle import Vehicle
from app.utils.validators import (
    normalize_plate,
    normalize_whatsapp,
    validate_cpf,
    validate_cnpj,
    validate_customer_data,
    validate_plate,
    validate_vehicle_data,
)


pytestmark = [pytest.mark.integration]


VALID_CPF = "52998224725"
VALID_CNPJ = "11222333000181"


def _set_csrf(client, token="token-csrf-clientes"):
    with client.session_transaction() as sess:
        sess["csrf_token"] = token
    return token


def _create_tenant(name="Oficina Alpha"):
    tenant = Tenant(
        name=name,
        slug=name.lower().replace(" ", "-"),
        business_type=Tenant.TYPE_AUTO_REPAIR,
        status=Tenant.STATUS_ACTIVE,
    )
    db.session.add(tenant)
    db.session.commit()
    return tenant


def test_brazilian_document_and_plate_validators():
    assert validate_cpf("529.982.247-25") is True
    assert validate_cpf("11111111111") is False
    assert validate_cnpj("11.222.333/0001-81") is True
    assert validate_cnpj("11222333000100") is False

    assert validate_plate("ABC1D23") is True
    assert validate_plate("abc-1234") is True
    assert validate_plate("AB1234") is False
    assert normalize_plate("abc-1d23") == "ABC1D23"
    assert normalize_whatsapp("(51) 99999-8888") == "51999998888"


def test_validate_customer_pf_and_pj_payloads():
    pf = validate_customer_data(
        {
            "person_type": "pf",
            "first_name": "Ana",
            "family_name": "Souza",
            "email": "ana@example.com",
            "phone": "51988887777",
            "whatsapp": "51 98888-7777",
            "document": VALID_CPF,
        }
    )
    assert pf.is_valid

    pj = validate_customer_data(
        {
            "person_type": "pj",
            "first_name": "Loja Centro",
            "family_name": "Oficina Centro Ltda",
            "email": "contato@oficina.example",
            "phone": "5133334444",
            "document": VALID_CNPJ,
        }
    )
    assert pj.is_valid

    bad_pf = validate_customer_data(
        {
            "person_type": "pf",
            "family_name": "Souza",
            "email": "ana@example.com",
            "phone": "51988887777",
            "document": "123",
        }
    )
    assert not bad_pf.is_valid


def test_validate_vehicle_payload():
    ok = validate_vehicle_data(
        {
            "plate": "ABC1D23",
            "make": "Volkswagen",
            "model": "Gol",
            "year": "2019",
            "color": "Prata",
            "mileage": "45000",
            "notes": "Cliente traz chave reserva",
        }
    )
    assert ok.is_valid

    bad = validate_vehicle_data({"plate": "XX", "make": "VW", "model": "Gol"})
    assert not bad.is_valid


def test_reception_creates_pf_customer_with_whatsapp(reception_client):
    token = _set_csrf(reception_client)
    response = reception_client.post(
        "/customers",
        data={
            "csrf_token": token,
            "person_type": "pf",
            "first_name": "Maria",
            "family_name": "Oliveira",
            "email": "maria.oliveira@example.com",
            "phone": "51999998888",
            "whatsapp": "(51) 99999-8888",
            "document": "529.982.247-25",
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    customer = db.session.execute(
        db.select(Customer).where(Customer.email == "maria.oliveira@example.com")
    ).scalar_one()
    assert customer.person_type == "pf"
    assert customer.document == VALID_CPF
    assert customer.whatsapp == "51999998888"
    assert customer.phone == "51999998888"


def test_reception_creates_pj_and_multiple_vehicles(reception_client, app):
    token = _set_csrf(reception_client)
    create = reception_client.post(
        "/customers",
        data={
            "csrf_token": token,
            "person_type": "pj",
            "first_name": "Filial Norte",
            "family_name": "Transportes Norte Ltda",
            "email": "frota@norte.example",
            "phone": "5133332211",
            "whatsapp": "51988887777",
            "document": "11.222.333/0001-81",
        },
        follow_redirects=False,
    )
    assert create.status_code in (302, 303)

    customer = db.session.execute(
        db.select(Customer).where(Customer.email == "frota@norte.example")
    ).scalar_one()

    for plate, model in (("ABC1D23", "Sprinter"), ("XYZ9A87", "Master")):
        token = _set_csrf(reception_client)
        response = reception_client.post(
            f"/customers/{customer.customer_id}/vehicles",
            data={
                "csrf_token": token,
                "plate": plate,
                "make": "Mercedes-Benz",
                "model": model,
                "year": "2020",
                "color": "Branco",
                "mileage": "10000",
                "notes": "",
            },
            follow_redirects=False,
        )
        assert response.status_code in (302, 303)

    vehicles = list(
        db.session.execute(
            db.select(Vehicle).where(Vehicle.customer_id == customer.customer_id)
        ).scalars()
    )
    assert len(vehicles) == 2
    assert {v.plate for v in vehicles} == {"ABC1D23", "XYZ9A87"}


def test_customer_detail_shows_vehicles_and_empty_history(reception_client):
    token = _set_csrf(reception_client)
    reception_client.post(
        "/customers",
        data={
            "csrf_token": token,
            "person_type": "pf",
            "first_name": "João",
            "family_name": "Santos",
            "email": "joao.santos@example.com",
            "phone": "51977776666",
            "whatsapp": "51977776666",
            "document": VALID_CPF,
        },
    )
    customer = db.session.execute(
        db.select(Customer).where(Customer.email == "joao.santos@example.com")
    ).scalar_one()

    token = _set_csrf(reception_client)
    reception_client.post(
        f"/customers/{customer.customer_id}/vehicles",
        data={
            "csrf_token": token,
            "plate": "RST1A23",
            "make": "Fiat",
            "model": "Uno",
            "year": "2015",
            "color": "Vermelho",
            "mileage": "80000",
            "notes": "",
        },
    )

    detail = reception_client.get(f"/customers/{customer.customer_id}")
    assert detail.status_code == 200
    body = detail.get_data(as_text=True)
    assert "RST1A23" in body
    assert "Fiat" in body
    assert "Histórico" in body
    assert "Nenhum orçamento ou ordem de serviço" in body or "histórico" in body.lower()
    assert "Cliente" in body or "clientes" in body.lower()


def test_customer_history_lists_existing_jobs(reception_client, app):
    token = _set_csrf(reception_client)
    reception_client.post(
        "/customers",
        data={
            "csrf_token": token,
            "person_type": "pf",
            "first_name": "Carla",
            "family_name": "Lima",
            "email": "carla.lima@example.com",
            "phone": "51966665555",
            "document": VALID_CPF,
        },
    )
    customer = db.session.execute(
        db.select(Customer).where(Customer.email == "carla.lima@example.com")
    ).scalar_one()

    with app.app_context():
        with reception_client.session_transaction() as sess:
            tenant_id = sess["current_tenant_id"]
        job = Job(
            tenant_id=tenant_id,
            job_date=date.today(),
            customer=customer.customer_id,
            total_cost=Decimal("150.00"),
            completed=False,
            paid=False,
        )
        db.session.add(job)
        db.session.commit()
        job_id = job.job_id

    detail = reception_client.get(f"/customers/{customer.customer_id}")
    assert detail.status_code == 200
    body = detail.get_data(as_text=True)
    assert f"#{job_id}" in body
    assert "R$" in body


def test_vehicle_rejects_cross_tenant_customer(app, admin_client):
    other = _create_tenant("Oficina Beta")
    foreign = Customer(
        tenant_id=other.tenant_id,
        person_type="pf",
        first_name="Outro",
        family_name="Tenant",
        email="outro@tenant.example",
        phone="51911112222",
        document="39053344705",
        whatsapp="51911112222",
    )
    db.session.add(foreign)
    db.session.commit()

    token = _set_csrf(admin_client)
    response = admin_client.post(
        f"/customers/{foreign.customer_id}/vehicles",
        data={
            "csrf_token": token,
            "plate": "QWE1R23",
            "make": "Ford",
            "model": "Ka",
            "year": "2018",
            "color": "Preto",
            "mileage": "1",
            "notes": "",
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303, 404)
    assert (
        db.session.execute(
            db.select(db.func.count()).select_from(Vehicle).where(Vehicle.plate == "QWE1R23")
        ).scalar()
        == 0
    )


def test_technician_cannot_manage_customers(technician_client):
    assert technician_client.get("/customers").status_code == 403
    token = _set_csrf(technician_client)
    assert (
        technician_client.post(
            "/customers",
            data={
                "csrf_token": token,
                "person_type": "pf",
                "family_name": "Hack",
                "email": "hack@example.com",
                "phone": "51900001111",
                "document": VALID_CPF,
            },
        ).status_code
        == 403
    )


def test_post_vehicle_without_csrf_is_forbidden(reception_client):
    token = _set_csrf(reception_client)
    reception_client.post(
        "/customers",
        data={
            "csrf_token": token,
            "person_type": "pf",
            "first_name": "CSRF",
            "family_name": "Teste",
            "email": "csrf.veiculo@example.com",
            "phone": "51955554444",
            "document": VALID_CPF,
        },
    )
    customer = db.session.execute(
        db.select(Customer).where(Customer.email == "csrf.veiculo@example.com")
    ).scalar_one()

    response = reception_client.post(
        f"/customers/{customer.customer_id}/vehicles",
        data={
            "plate": "CSRF123",
            "make": "VW",
            "model": "Polo",
            "year": "2021",
            "color": "Azul",
            "mileage": "10",
        },
    )
    assert response.status_code == 403


def test_orm_rejects_vehicle_for_foreign_customer(app, admin_client):
    other = _create_tenant("Oficina Gama")
    foreign = Customer(
        tenant_id=other.tenant_id,
        person_type="pf",
        first_name="Gama",
        family_name="Cliente",
        email="gama@tenant.example",
        phone="51922223333",
        document="39053344705",
    )
    db.session.add(foreign)
    db.session.commit()

    with admin_client.session_transaction() as sess:
        tenant_id = sess["current_tenant_id"]

    from app.models.base import TenantContextError

    vehicle = Vehicle(
        tenant_id=tenant_id,
        customer_id=foreign.customer_id,
        plate="ORM1A23",
        make="Toyota",
        model="Corolla",
        year=2017,
        color="Cinza",
        mileage=30000,
    )
    with pytest.raises(TenantContextError):
        vehicle.save()
