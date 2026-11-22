let baseUrl;
try {
  baseUrl = new URL(
    process.env.HARBOUR_API_BASE_URL || "http://127.0.0.1:8000/api/v1",
  );
} catch {
  console.error("HARBOUR_API_BASE_URL must be a valid local API URL.");
  process.exit(1);
}
const allowedHosts = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);

if (
  baseUrl.protocol !== "http:" ||
  !allowedHosts.has(baseUrl.hostname) ||
  baseUrl.username ||
  baseUrl.password ||
  baseUrl.search ||
  baseUrl.hash
) {
  console.error("Refusing to run: the smoke test is restricted to a local HTTP API.");
  process.exit(1);
}

const email = process.env.HARBOUR_SMOKE_EMAIL?.trim();
const password = process.env.HARBOUR_SMOKE_PASSWORD;
const fullName = process.env.HARBOUR_SMOKE_FULL_NAME?.trim() || "Harbour Smoke Test";
const organizationName = process.env.HARBOUR_SMOKE_ORGANIZATION?.trim();
const organizationType = process.env.HARBOUR_SMOKE_ORGANIZATION_TYPE || "OTHER";
const organizationTypes = new Set([
  "HOSTEL",
  "RESIDENTIAL",
  "HOTEL",
  "COWORKING",
  "HEALTHCARE",
  "OTHER",
]);

if (!email || !password || !organizationName) {
  console.error(
    "Set HARBOUR_SMOKE_EMAIL, HARBOUR_SMOKE_PASSWORD, and HARBOUR_SMOKE_ORGANIZATION before running the smoke test.",
  );
  process.exit(1);
}
if (password.length < 12 || password.length > 128) {
  console.error("HARBOUR_SMOKE_PASSWORD must be between 12 and 128 characters.");
  process.exit(1);
}
if (!organizationTypes.has(organizationType)) {
  console.error("HARBOUR_SMOKE_ORGANIZATION_TYPE is not a supported organization type.");
  process.exit(1);
}

async function request(path, { method = "GET", token, body } = {}) {
  let response;
  try {
    response = await fetch(
      new URL(`${baseUrl.pathname.replace(/\/+$/, "")}${path}`, baseUrl.origin),
      {
      method,
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(token === undefined ? {} : { Authorization: `Bearer ${token}` }),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      },
    );
  } catch {
    throw new Error(`${method} ${path} could not reach the local API.`);
  }

  if (!response.ok) {
    throw new Error(`${method} ${path} returned HTTP ${response.status}.`);
  }
  if (response.status === 204) return undefined;
  return response.json();
}

try {
  const registration = await request("/auth/register", {
    method: "POST",
    body: {
      full_name: fullName,
      email,
      password,
      organization_name: organizationName,
      organization_type: organizationType,
    },
  });
  const login = await request("/auth/login", {
    method: "POST",
    body: { email, password },
  });
  const profile = await request("/auth/me", { token: login.access_token });

  if (
    profile.id !== registration.id ||
    profile.email.toLowerCase() !== email.toLowerCase() ||
    !profile.memberships.some(
      (membership) =>
        membership.organization_id === registration.organization.id &&
        membership.role === "ORGANIZATION_ADMIN" &&
        membership.status === "ACTIVE",
    )
  ) {
    throw new Error("The authenticated profile did not match the new manager account.");
  }

  await request("/auth/logout", { method: "POST", token: login.access_token });
  console.log("Local auth API smoke test passed: registration, login, profile, and logout.");
  console.log("A development account and organization were created and remain in the local database.");
} catch (error) {
  console.error(error instanceof Error ? error.message : "The local auth API smoke test failed.");
  process.exitCode = 1;
}
