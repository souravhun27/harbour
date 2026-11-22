import { useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import { InviteLinkEntry } from "../components/InviteLinkEntry";
import { errorMessage, fieldError, register } from "../lib/api";
import type { OrganizationType, RegisterRequest } from "../types/api";

const organizationTypes: { value: OrganizationType; label: string }[] = [
  { value: "HOSTEL", label: "Student housing / hostel" },
  { value: "RESIDENTIAL", label: "Residential property" },
  { value: "HOTEL", label: "Hotel / hospitality" },
  { value: "COWORKING", label: "Coworking / commercial space" },
  { value: "HEALTHCARE", label: "Healthcare facility" },
  { value: "OTHER", label: "Other" },
];

interface FormErrors {
  full_name?: string;
  email?: string;
  password?: string;
  organization_name?: string;
}

function validate(
  fullName: string,
  email: string,
  password: string,
  organizationName: string,
): FormErrors {
  const errors: FormErrors = {};
  if (!fullName.trim()) errors.full_name = "Enter your full name.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
    errors.email = "Enter a valid email address.";
  }
  if (password.length < 12 || password.length > 128) {
    errors.password = "Use a password between 12 and 128 characters.";
  }
  if (!organizationName.trim()) errors.organization_name = "Enter an organization name.";
  return errors;
}

export function RegisterPage({ navigate }: { navigate: Navigate }) {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [organizationType, setOrganizationType] = useState<OrganizationType>("HOSTEL");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errors, setErrors] = useState<FormErrors>({});
  const [formError, setFormError] = useState("");
  const [createdOrganization, setCreatedOrganization] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) return;
    setFormError("");
    const validationErrors = validate(fullName, email, password, organizationName);
    setErrors(validationErrors);
    if (Object.keys(validationErrors).length > 0) return;

    const payload: RegisterRequest = {
      full_name: fullName.trim(),
      email: email.trim().toLowerCase(),
      password,
      organization_name: organizationName.trim(),
      organization_type: organizationType,
    };

    setIsSubmitting(true);
    try {
      const result = await register(payload);
      setCreatedOrganization(result.organization.name);
    } catch (reason) {
      setFormError(errorMessage(reason, "We couldn’t create your workspace. Please try again."));
      setErrors({
        full_name: fieldError(reason, "full_name"),
        email: fieldError(reason, "email"),
        password: fieldError(reason, "password"),
        organization_name: fieldError(reason, "organization_name"),
      });
    } finally {
      setIsSubmitting(false);
    }
  }

  if (createdOrganization) {
    return (
      <main className="auth-page">
        <div className="auth-side-note"><Brand navigate={navigate} /></div>
        <section className="success-card" aria-labelledby="registration-success-heading">
          <span className="success-mark" aria-hidden="true">✓</span>
          <p className="section-overline">WORKSPACE CREATED</p>
          <h1 id="registration-success-heading">A good place<br />to get started.</h1>
          <p><strong>{createdOrganization}</strong> is ready. Sign in to continue to Harbour.</p>
          <RouteLink to="/login?registered=1" navigate={navigate} className="button button-primary button-large">
            Continue to sign in <span aria-hidden="true">→</span>
          </RouteLink>
          <p className="success-note">For security, creating a workspace does not sign you in automatically.</p>
        </section>
        <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
      </main>
    );
  }

  return (
    <main className="auth-page auth-page-register">
      <a className="skip-link" href="#register-content">Skip to registration</a>
      <div className="auth-side-note"><Brand navigate={navigate} /></div>
      <section className="register-layout" id="register-content">
        <div className="register-intro">
          <p className="section-overline">YOUR WORKSPACE STARTS HERE</p>
          <h1>Make room<br /><em>for better work.</em></h1>
          <p>Create a Harbour workspace for your property. You’ll be its Organization Admin, the owner.</p>
          <div className="register-benefits">
            <div><span>01</span><p>You own the organization: settings, people and who can manage what.</p></div>
            <div><span>02</span><p>Invite managers to run day-to-day operations. They invite staff and residents.</p></div>
            <div><span>03</span><p>Print room QR codes so anyone can report a problem without an account.</p></div>
          </div>
        </div>
        <div className="auth-card register-card">
          <div className="form-card-heading">
            <div><h2>Create your workspace</h2><p>Start with your details and organization.</p></div>
            <span className="step-count">01 <i>/ 01</i></span>
          </div>
          {formError && <p className="form-alert" role="alert">{formError}</p>}
          <form onSubmit={handleSubmit} noValidate>
            <div className="form-field">
              <label htmlFor="register-name">Your full name</label>
              <input
                id="register-name"
                name="full_name"
                autoComplete="name"
                required
                value={fullName}
                aria-invalid={Boolean(errors.full_name)}
                aria-describedby={errors.full_name ? "register-name-error" : undefined}
                onChange={(event) => setFullName(event.target.value)}
              />
              {errors.full_name && <span className="field-error" id="register-name-error">{errors.full_name}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="register-email">Work email</label>
              <input
                id="register-email"
                name="email"
                type="email"
                autoComplete="email"
                autoCapitalize="none"
                spellCheck={false}
                required
                value={email}
                aria-invalid={Boolean(errors.email)}
                aria-describedby={errors.email ? "register-email-error" : undefined}
                onChange={(event) => setEmail(event.target.value)}
              />
              {errors.email && <span className="field-error" id="register-email-error">{errors.email}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="register-password">Password</label>
              <div className="password-input">
                <input
                  id="register-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={128}
                  required
                  value={password}
                  aria-invalid={Boolean(errors.password)}
                  aria-describedby={errors.password ? "register-password-error" : "password-hint"}
                  onChange={(event) => setPassword(event.target.value)}
                />
                <button
                  type="button"
                  className="reveal-password"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
              <span className={errors.password ? "field-error" : "field-hint"} id={errors.password ? "register-password-error" : "password-hint"}>
                {errors.password ?? "Use 12–128 characters."}
              </span>
            </div>
            <div className="form-section-label"><span>YOUR ORGANIZATION</span><i /></div>
            <div className="form-field">
              <label htmlFor="organization-name">Organization name</label>
              <input
                id="organization-name"
                name="organization_name"
                autoComplete="organization"
                required
                value={organizationName}
                aria-invalid={Boolean(errors.organization_name)}
                aria-describedby={errors.organization_name ? "organization-name-error" : undefined}
                onChange={(event) => setOrganizationName(event.target.value)}
              />
              {errors.organization_name && <span className="field-error" id="organization-name-error">{errors.organization_name}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="organization-type">Organization type</label>
              <select
                id="organization-type"
                name="organization_type"
                value={organizationType}
                onChange={(event) => {
                  const selectedType = organizationTypes.find(
                    (item) => item.value === event.target.value,
                  );
                  if (selectedType) setOrganizationType(selectedType.value);
                }}
              >
                {organizationTypes.map((item) => (
                  <option value={item.value} key={item.value}>{item.label}</option>
                ))}
              </select>
            </div>
            <p className="manager-note"><span aria-hidden="true">↳</span> You’ll be the Organization Admin (owner) of this workspace.</p>
            <button className="button button-primary auth-submit" type="submit" disabled={isSubmitting}>
              {isSubmitting ? <><span className="button-spinner" aria-hidden="true" /> Creating workspace…</> : <>Create workspace <span aria-hidden="true">→</span></>}
            </button>
          </form>
          <p className="auth-switch">
            Already have a Harbour account?{" "}
            <RouteLink to="/login" navigate={navigate}>Sign in</RouteLink>
          </p>
          <InviteLinkEntry navigate={navigate} />
          <p className="auth-scope-note">This creates a new organization. Managers, staff and residents don’t sign up here: they join through the invitation link they receive.</p>
        </div>
      </section>
      <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
    </main>
  );
}
