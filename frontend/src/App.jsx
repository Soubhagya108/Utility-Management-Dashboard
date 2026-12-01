
import "./App.css";
import KpiCard from "./components/KpiCard";
import { useState } from "react";

const plantData = {
  Chakan: {
    utilities: [
      {
        title: "Electricity",
        value: "1,250",
        unit: "kWh",
        icon: "⚡",
        status: "Simulated reading",
      },
      {
        title: "Water",
        value: "850",
        unit: "KL",
        icon: "💧",
        status: "Simulated reading",
      },
      {
        title: "Compressed Air",
        value: "420",
        unit: "Nm³",
        icon: "🌬️",
        status: "Simulated reading",
      },
      {
        title: "Gas",
        value: "320",
        unit: "SCM",
        icon: "🔥",
        status: "Simulated reading",
      },
      {
        title: "Diesel",
        value: "150",
        unit: "L",
        icon: "⛽",
        status: "Simulated reading",
      },
    ],
    production: "12,500",
    electricity: "1,250",
    energyPerUnit: "0.10",
  },

  Vithalapur: {
    utilities: [
      {
        title: "Electricity",
        value: "1,800",
        unit: "kWh",
        icon: "⚡",
        status: "Simulated reading",
      },
      {
        title: "Water",
        value: "1,100",
        unit: "KL",
        icon: "💧",
        status: "Simulated reading",
      },
      {
        title: "Compressed Air",
        value: "600",
        unit: "Nm³",
        icon: "🌬️",
        status: "Simulated reading",
      },
      {
        title: "Gas",
        value: "450",
        unit: "SCM",
        icon: "🔥",
        status: "Simulated reading",
      },
      {
        title: "Diesel",
        value: "200",
        unit: "L",
        icon: "⛽",
        status: "Simulated reading",
      },
    ],
    production: "15,000",
    electricity: "1,800",
    energyPerUnit: "0.12",
  },

  Pune: {
    utilities: [
      {
        title: "Electricity",
        value: "950",
        unit: "kWh",
        icon: "⚡",
        status: "Simulated reading",
      },
      {
        title: "Water",
        value: "700",
        unit: "KL",
        icon: "💧",
        status: "Simulated reading",
      },
      {
        title: "Compressed Air",
        value: "350",
        unit: "Nm³",
        icon: "🌬️",
        status: "Simulated reading",
      },
      {
        title: "Gas",
        value: "280",
        unit: "SCM",
        icon: "🔥",
        status: "Simulated reading",
      },
      {
        title: "Diesel",
        value: "100",
        unit: "L",
        icon: "⛽",
        status: "Simulated reading",
      },
    ],
    production: "10,000",
    electricity: "950",
    energyPerUnit: "0.095",
  },
};

function App() {
  const [selectedPlant, setSelectedPlant] = useState("Chakan");
  const currentPlant = plantData[selectedPlant];

  return (

    <div className="dashboard">

      <aside className="sidebar">
        <h2 className="logo">
          Utility<span>Monitor</span>
        </h2>

        <p className="menu-heading">MAIN MENU</p>

        <nav>

          <a className="nav-link active" href="#">Overview</a>
          <a className="nav-link" href="#">Electricity</a>
          <a className="nav-link" href="#">Water</a>
          <a className="nav-link" href="#">Compressed Air</a>
          <a className="nav-link" href="#">Gas</a>
          <a className="nav-link" href="#">Diesel</a>
          <a className="nav-link" href="#">Production</a>
        </nav>
      </aside>

      <main className="main-content">

        <header className="topbar">

          <div>
            <h1>Utility Dashboard</h1>
            <p>Industrial Utility Monitoring System</p>
          </div>

          <div className="plant-selector">
            <label>Select Plant: </label>

            <select
              value={selectedPlant}
              onChange={(event) => setSelectedPlant(event.target.value)}
            >
              <option value="Chakan">Chakan</option>
              <option value="Vithalapur">Vithalapur</option>
              <option value="Pune">Pune</option>
            </select>
            {/* <p>Currently viewing: {selectedPlant}</p> */}
          </div>


          {/* <div className="demo-label">DEMO DATA</div> */}
        </header>

        <section className="overview-section">
          <h2>Utility Overview</h2>

          <div className="kpi-grid">

            {currentPlant.utilities.map((utility) => (
              <KpiCard
                key={utility.title}
                title={utility.title}
                value={utility.value}
                unit={utility.unit}
                icon={utility.icon}
                status={utility.status}
              />
            ))}

          </div>
        </section>

        <section className="production-section">
          <h2>Production vs Consumption</h2>

          <div className="production-card">

            <div>
              <p>Total Production</p>
              <h3>{currentPlant.production} <span>Units</span></h3>
            </div>

            <div>
              <p>Electricity Consumption</p>
              <h3>{currentPlant.electricity} <span>kWh</span></h3>
            </div>

            <div>
              <p>Energy per Unit</p>
              <h3>{currentPlant.energyPerUnit} <span>kWh/unit</span></h3>
            </div>

          </div>
        </section>

      </main>
    </div>
  );
}

export default App;
