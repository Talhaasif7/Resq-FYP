export function safeReturnPath(value: unknown): string {
  if (
    typeof value !== "string" ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    Array.from(value).some((char) => char === "\\" || char.charCodeAt(0) < 32)
  )
    return "/dashboard";
  const target = new URL(value, window.location.origin);
  if (
    target.origin !== window.location.origin ||
    [
      "/signin",
      "/signup",
      "/auth/callback",
      "/forgot-password",
      "/reset-password",
      "/verify-email",
    ].includes(target.pathname)
  ) {
    return "/dashboard";
  }
  return target.pathname + target.search + target.hash;
}
