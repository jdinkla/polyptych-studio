import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import { Compose } from "./pages/Compose";
import { Job } from "./pages/Job";
import { Jobs } from "./pages/Jobs";
import { Styles } from "./pages/Styles";

function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="panels">
        <span />
        <span />
        <span />
        <span />
      </span>
      Polyptych
    </Link>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <div className="shell">
        <header className="topbar">
          <Brand />
          <nav>
            <NavLink to="/" end>
              Compose
            </NavLink>
            <NavLink to="/styles">Styles</NavLink>
            <NavLink to="/jobs">Runs</NavLink>
          </nav>
        </header>
        <Routes>
          <Route path="/" element={<Compose />} />
          <Route path="/styles" element={<Styles />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/jobs/:id" element={<Job />} />
        </Routes>
      </div>
    </BrowserRouter>
  );
}
