// The agent service may call read-only endpoints, and only in the timetable and assessment areas.
permit (
    principal == Service::"agent",
    action == Action::"callInternal",
    resource is Endpoint
) when {
    resource.readOnly && (resource.area == "timetable" || resource.area == "assessment")
};

// Whatever else is written, the agent may never call an endpoint that changes anything.
forbid (
    principal == Service::"agent",
    action,
    resource is Endpoint
) unless { resource.readOnly };