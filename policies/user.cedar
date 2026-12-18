// A user may view, save and delete only journeys they own.
permit (
    principal is User,
    action in [Action::"viewJourney", Action::"saveJourney", Action::"deleteJourney"],
    resource is Journey
) when { resource.owner == principal };