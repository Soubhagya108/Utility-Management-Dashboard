import { useState } from "react";
import PlantSelectionProvider from "./context/PlantSelectionProvider";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";

function App() {
  const [showDashboardPreview, setShowDashboardPreview] = useState(false);

  if (showDashboardPreview) {
    return (
      <PlantSelectionProvider>
        <DashboardPage />
      </PlantSelectionProvider>
    );
  }

  return <LoginPage onDashboardPreview={() => setShowDashboardPreview(true)} />;
}

export default App;
