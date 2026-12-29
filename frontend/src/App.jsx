import { useCallback, useState } from "react";
import PlantSelectionProvider from "./context/PlantSelectionProvider";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import {
  readPreviewAccess,
  writePreviewAccess,
} from "./utils/previewWorkspaceStorage";

function App({ initialShowDashboardPreview, storage } = {}) {
  const [showDashboardPreview, setShowDashboardPreview] = useState(() =>
    typeof initialShowDashboardPreview === "boolean"
      ? initialShowDashboardPreview
      : readPreviewAccess(storage),
  );

  const handleEnterPreview = useCallback(() => {
    writePreviewAccess(true, storage);
    setShowDashboardPreview(true);
  }, [storage]);

  const handleExitPreview = useCallback(() => {
    writePreviewAccess(false, storage);
    setShowDashboardPreview(false);
  }, [storage]);

  if (showDashboardPreview) {
    return (
      <PlantSelectionProvider>
        <DashboardPage onReturnToLogin={handleExitPreview} />
      </PlantSelectionProvider>
    );
  }

  return <LoginPage onDashboardPreview={handleEnterPreview} />;
}

export default App;
