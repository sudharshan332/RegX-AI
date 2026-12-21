export const ROLE_SUPER = "super_admin";
export const ROLE_ADMIN = "admin";
export const ROLE_BRANCH = "branch_owner";
export const ROLE_MEMBER = "team_member";
export const ROLE_VIEW = "view_member";

export function roleOf(user) {
  return user?.role || ROLE_VIEW;
}

export function canMutateDashboard(user) {
  return roleOf(user) !== ROLE_VIEW;
}

export function canEditOwners(user) {
  return [ROLE_SUPER, ROLE_ADMIN, ROLE_BRANCH].includes(roleOf(user));
}

export function canManageAccess(user) {
  return roleOf(user) === ROLE_SUPER || roleOf(user) === ROLE_ADMIN;
}

export function canOnboard(user) {
  return roleOf(user) === ROLE_SUPER;
}

export function roleLabel(role) {
  switch (role) {
    case ROLE_SUPER:
      return "Super admin";
    case ROLE_ADMIN:
      return "Admin";
    case ROLE_BRANCH:
      return "Branch Owner";
    case ROLE_MEMBER:
      return "Team member";
    default:
      return "View Member";
  }
}
