import { useState } from "react";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";

function App() {
  const [showDashboardPreview, setShowDashboardPreview] = useState(false);

  if (showDashboardPreview) {
    return <DashboardPage />;
  }

  return <LoginPage onDashboardPreview={() => setShowDashboardPreview(true)} />;
}

export default App;
