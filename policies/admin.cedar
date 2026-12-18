// Only administrators may open the admin area.
permit (
    principal is User,
    action == Action::"viewAdmin",
    resource is AdminArea
) when { principal.role == "ADMIN" };