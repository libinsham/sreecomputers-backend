from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import audit
from apps.accounts.models import Role, User
from apps.core.permissions import HasCRMAccess, IsManagerOrAbove
from .models import Company, Customer, FollowUp, Lead, LeadSource, normalize_email, normalize_phone
from .selectors import visible_companies, visible_customers, visible_leads
from .serializers import CompanySerializer, CustomerSerializer, FollowUpSerializer, LeadSerializer, LeadSourceSerializer


class CRMBase(viewsets.ModelViewSet):
    permission_classes = [HasCRMAccess]

    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)
        audit.record("crm.created", actor=self.request.user, target=obj, request=self.request)


class LeadSourceViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = LeadSource.objects.filter(is_active=True)
    serializer_class = LeadSourceSerializer
    permission_classes = [HasCRMAccess]


class CompanyViewSet(CRMBase):
    serializer_class = CompanySerializer
    def get_queryset(self): return visible_companies(self.request.user)


class CustomerViewSet(CRMBase):
    serializer_class = CustomerSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    def get_queryset(self): return visible_customers(self.request.user)

    def perform_update(self, serializer):
        obj = serializer.save()
        audit.record(audit.CUSTOMER_UPDATED, actor=self.request.user, target=obj, request=self.request)


class LeadViewSet(CRMBase):
    serializer_class = LeadSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    def get_queryset(self): return visible_leads(self.request.user)

    def perform_create(self, serializer):
        assigned = serializer.validated_data.get("assigned_to") or self.request.user
        if self.request.user.role not in {Role.SUPER_ADMIN, Role.MANAGER} and assigned.pk != self.request.user.pk:
            raise PermissionDenied("Sales employees can assign new leads only to themselves.")
        obj = serializer.save(created_by=self.request.user, assigned_to=assigned)
        audit.record(audit.LEAD_CREATED, actor=self.request.user, target=obj, request=self.request)

    def perform_update(self, serializer):
        current = serializer.instance
        assigned = serializer.validated_data.get("assigned_to", current.assigned_to)
        if self.request.user.role not in {Role.SUPER_ADMIN, Role.MANAGER} and assigned and assigned.pk != self.request.user.pk:
            raise PermissionDenied("Only a Manager or Super Admin can reassign leads.")
        obj = serializer.save()
        audit.record(audit.LEAD_UPDATED, actor=self.request.user, target=obj, request=self.request)

    @action(detail=False, methods=["get"], url_path="duplicates")
    def duplicates(self, request):
        phone = normalize_phone(request.query_params.get("phone", ""))
        email = normalize_email(request.query_params.get("email", ""))
        if not phone and not email:
            raise ValidationError("Provide a phone number or email address.")
        # Compare normalized values so spaces, country-code punctuation and email case do not hide duplicates.
        lead_matches = [obj for obj in visible_leads(request.user).iterator()
                        if (phone and normalize_phone(obj.phone) == phone) or
                           (email and normalize_email(obj.email) == email)][:10]
        customer_matches = [obj for obj in visible_customers(request.user).iterator()
                            if (phone and normalize_phone(obj.phone) == phone) or
                               (email and normalize_email(obj.email) == email)][:10]
        return Response({
            "leads": LeadSerializer(lead_matches, many=True).data,
            "customers": CustomerSerializer(customer_matches, many=True).data,
        })

    @action(detail=True, methods=["post"], permission_classes=[IsManagerOrAbove])
    def share(self, request, pk=None):
        lead = self.get_object()
        user_ids = request.data.get("user_ids", [])
        if not isinstance(user_ids, list): raise ValidationError({"user_ids": "Expected a list."})
        users = list(User.objects.filter(pk__in=user_ids, is_active=True))
        if len(users) != len(set(user_ids)): raise ValidationError({"user_ids": "One or more users are invalid."})
        lead.shared_with.set(users)
        audit.record(audit.LEAD_SHARING_CHANGED, actor=request.user, target=lead, request=request,
                     changes={"shared_with": user_ids})
        return Response(LeadSerializer(lead).data)

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        lead = self.get_object()
        if lead.status == Lead.Status.WON and lead.customer_id:
            return Response(CustomerSerializer(lead.customer).data)
        data = {
            "name": request.data.get("name") or lead.name,
            "phone": request.data.get("phone") or lead.phone,
            "email": request.data.get("email") or lead.email,
            "kind": request.data.get("kind", Customer.Kind.INDIVIDUAL),
            "company_name": lead.company_name,
        }
        customer_id = request.data.get("customer_id")
        if customer_id:
            try:
                customer = visible_customers(request.user).get(pk=customer_id)
            except Customer.DoesNotExist:
                raise ValidationError({"customer_id": "Select a customer you are allowed to access."})
        else:
            company = lead.company
            if company is None and lead.company_name:
                company, _ = Company.objects.get_or_create(
                    name=lead.company_name.strip(),
                    defaults={"created_by": request.user},
                )
            customer = Customer.objects.create(name=data["name"], phone=data["phone"], email=data["email"],
                kind=data["kind"], company=company, created_by=request.user)
        lead.customer = customer
        lead.status = Lead.Status.WON
        lead.converted_at = timezone.now()
        lead.converted_by = request.user
        lead.save(update_fields=["customer", "status", "converted_at", "converted_by", "updated_at"])
        audit.record(audit.LEAD_CUSTOMER_LINKED if customer_id else audit.LEAD_CONVERTED,
                     actor=request.user, target=lead, request=request, changes={"customer_id": customer.pk})
        return Response(CustomerSerializer(customer).data, status=status.HTTP_201_CREATED)


class FollowUpViewSet(CRMBase):
    serializer_class = FollowUpSerializer
    def get_queryset(self): return FollowUp.objects.filter(lead__in=visible_leads(self.request.user)).select_related("lead")
    def perform_create(self, serializer):
        lead = serializer.validated_data["lead"]
        if not visible_leads(self.request.user).filter(pk=lead.pk).exists(): raise PermissionDenied("You cannot access this lead.")
        serializer.save(created_by=self.request.user)
