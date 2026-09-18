"""
Models Package
SQLAlchemy ORM models for the AutoBox 11
"""
from app.extensions import db
from app.models.customer import Customer
from app.models.vehicle import Vehicle
from app.models.estimate import Estimate, EstimateItem, EstimateDecision
from app.models.work_order import (
    WorkOrder,
    WorkOrderItem,
    WorkOrderStatusHistory,
    WorkOrderChecklist,
)
from app.models.inspection import VehicleInspection, InspectionPhoto
from app.models.payment import Payment, Receipt
from app.models.job import Job, JobService, JobPart
from app.models.service import Service
from app.models.part import Part
from app.models.user import User
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.models.inventory import Inventory, InventoryTransaction
from app.models.subscription import Subscription

__all__ = [
    'db',
    'Customer',
    'Vehicle',
    'Estimate',
    'EstimateItem',
    'EstimateDecision',
    'WorkOrder',
    'WorkOrderItem',
    'WorkOrderStatusHistory',
    'WorkOrderChecklist',
    'VehicleInspection',
    'InspectionPhoto',
    'Payment',
    'Receipt',
    'Job',
    'JobService',
    'JobPart',
    'Service',
    'Part',
    'User',
    'Tenant',
    'TenantMembership',
    'Inventory',
    'InventoryTransaction',
    'Subscription',
]
