from rest_framework.permissions import BasePermission


class RolePermission(BasePermission):
    roles: tuple = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.roles)


class IsAdmin(RolePermission):
    roles = ("admin",)


class CanViewDashboard(RolePermission):
    roles = ("admin", "auditor")


class CanOperateStock(RolePermission):
    roles = ("admin", "technician")
