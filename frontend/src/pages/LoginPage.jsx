import { useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Eye,
  EyeOff,
  Factory,
  LockKeyhole,
  Mail,
  ShieldCheck,
  Zap,
} from "lucide-react";
import "./LoginPage.css";

function LoginPage({ onDashboardPreview }) {
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [errors, setErrors] = useState({});
  const [notice, setNotice] = useState("");

  function handleSubmit(event) {
    event.preventDefault();

    const nextErrors = {};
    const trimmedIdentifier = identifier.trim();

    if (!trimmedIdentifier) {
      nextErrors.identifier = "Enter your email address or username.";
    } else if (
      trimmedIdentifier.includes("@") &&
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedIdentifier)
    ) {
      nextErrors.identifier = "Enter a valid email address.";
    }

    if (!password) {
      nextErrors.password = "Enter your password.";
    }

    setErrors(nextErrors);
    setNotice(
      Object.keys(nextErrors).length === 0
        ? "Your details are valid. Authentication is not connected yet."
        : "",
    );
  }

  function updateIdentifier(value) {
    setIdentifier(value);
    setErrors((current) => ({ ...current, identifier: "" }));
    setNotice("");
  }

  function updatePassword(value) {
    setPassword(value);
    setErrors((current) => ({ ...current, password: "" }));
    setNotice("");
  }

  return (
    <main className="login-page">
      <section className="login-brand-panel" aria-label="System overview">
        <div className="login-brand-content">
          <div className="login-brand" aria-label="Utility Monitor">
            <span className="login-brand-mark">
              <Zap size={21} fill="currentColor" aria-hidden="true" />
            </span>
            <span className="login-brand-name">
              Utility<span>Monitor</span>
              <small>INDUSTRIAL EMS</small>
            </span>
          </div>

          <div className="brand-message">
            <p className="login-eyebrow">
              <span className="eyebrow-line" />
              INDUSTRIAL UTILITY MANAGEMENT
            </p>
            <h1>
              Clarity for every
              <br />
              <span>kilowatt</span> and drop.
            </h1>
            <p className="brand-description">
              One connected view of your utilities, operations, and the resources
              that keep production moving.
            </p>
          </div>

          <div className="energy-visual" aria-hidden="true">
            <div className="visual-grid" />
            <div className="visual-orbit orbit-one" />
            <div className="visual-orbit orbit-two" />
            <div className="visual-orbit orbit-three" />
            <div className="visual-core">
              <Zap size={27} fill="currentColor" />
            </div>
            <div className="visual-node node-top">
              <Activity size={17} />
            </div>
            <div className="visual-node node-left">
              <Factory size={17} />
            </div>
            <div className="visual-node node-right">
              <Zap size={17} />
            </div>
            <span className="visual-label label-top">LIVE OPERATIONS</span>
            <span className="visual-label label-bottom">ENERGY INTELLIGENCE</span>
            <div className="visual-trend">
              <span className="trend-caption">RESOURCE EFFICIENCY</span>
              <svg viewBox="0 0 174 38" role="presentation">
                <path d="M1 30 C18 30 18 21 35 23 S51 29 65 17 S88 16 101 19 S119 9 132 12 S151 5 173 3" />
              </svg>
            </div>
          </div>

          <div className="brand-benefits">
            <div className="benefit-item">
              <span className="benefit-icon"><Activity size={16} /></span>
              <span><strong>Operational visibility</strong><small>Across every plant and utility</small></span>
            </div>
            <div className="benefit-item">
              <span className="benefit-icon"><ShieldCheck size={16} /></span>
              <span><strong>Built for industry</strong><small>Designed for your operations team</small></span>
            </div>
          </div>
        </div>
        <div className="brand-panel-footer">
          <span>UTILITY MONITORING PLATFORM</span>
          <span>© 2026 ThirdEye AI</span>
        </div>
      </section>

      <section className="login-form-panel" aria-labelledby="login-title">
        <div className="login-form-wrap">
          <div className="mobile-login-brand" aria-hidden="true">
            <span className="login-brand-mark">
              <Zap size={20} fill="currentColor" />
            </span>
            <span className="login-brand-name">ThirdEye<span>AI</span></span>
          </div>

          <div className="login-heading">
            <span className="login-lock-icon"><LockKeyhole size={18} /></span>
            <p className="form-eyebrow">WELCOME BACK</p>
            <h2 id="login-title">Sign in to your account</h2>
            <p>Access your utility operations workspace.</p>
          </div>

          <form className="login-form" onSubmit={handleSubmit} noValidate>
            <div className="form-field">
              <label htmlFor="login-identifier">Email address or username</label>
              <div className={`input-shell${errors.identifier ? " has-error" : ""}`}>
                <Mail size={17} aria-hidden="true" />
                <input
                  id="login-identifier"
                  name="identifier"
                  type="text"
                  autoComplete="username"
                  placeholder="name@company.com"
                  value={identifier}
                  onChange={(event) => updateIdentifier(event.target.value)}
                  aria-invalid={Boolean(errors.identifier)}
                  aria-describedby={errors.identifier ? "identifier-error" : undefined}
                />
              </div>
              {errors.identifier && (
                <span className="field-error" id="identifier-error" role="alert">
                  {errors.identifier}
                </span>
              )}
            </div>

            <div className="form-field">
              <div className="field-label-row">
                <label htmlFor="login-password">Password</label>
                <button className="forgot-password" type="button" disabled>
                  Forgot password?
                </button>
              </div>
              <div className={`input-shell${errors.password ? " has-error" : ""}`}>
                <LockKeyhole size={17} aria-hidden="true" />
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(event) => updatePassword(event.target.value)}
                  aria-invalid={Boolean(errors.password)}
                  aria-describedby={errors.password ? "password-error" : undefined}
                />
                <button
                  className="password-visibility"
                  type="button"
                  onClick={() => setShowPassword((visible) => !visible)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
              {errors.password && (
                <span className="field-error" id="password-error" role="alert">
                  {errors.password}
                </span>
              )}
            </div>

            <label className="remember-option">
              <input
                type="checkbox"
                checked={rememberMe}
                onChange={(event) => setRememberMe(event.target.checked)}
              />
              <span className="remember-check" aria-hidden="true" />
              <span>Remember me</span>
            </label>

            <button className="sign-in-button" type="submit">
              Sign in
              <ArrowUpRight size={17} aria-hidden="true" />
            </button>

            <p className="form-notice" aria-live="polite">
              {notice}
            </p>
          </form>

          <div className="secure-note">
            <ShieldCheck size={16} aria-hidden="true" />
            <span>Your workspace is designed with security in mind.</span>
          </div>
          <button
            className="dashboard-preview-link"
            type="button"
            onClick={onDashboardPreview}
          >
            View dashboard preview
          </button>
          <p className="login-form-footer">
            <span>Developed by Soubhagya Vashistha</span>
            <span>
              For any query, connect at{" "}
              <a href="mailto:soubhagya.vashistha@jbmgroup.com">
                soubhagya.vashistha@jbmgroup.com
              </a>
            </span>
          </p>
        </div>
      </section>
    </main>
  );
}

export default LoginPage;
