import { Droplet, Flame, Fuel, Wind, Zap } from "lucide-react";

export const plantData = {
  Chakan: {
    utilities: [
      { title: "Electricity", value: "1,250", unit: "kWh", icon: Zap, tone: "blue" },
      { title: "Water", value: "850", unit: "KL", icon: Droplet, tone: "cyan" },
      { title: "Compressed air", value: "420", unit: "Nm³", icon: Wind, tone: "violet" },
      { title: "Gas", value: "320", unit: "SCM", icon: Flame, tone: "amber" },
      { title: "Diesel", value: "150", unit: "L", icon: Fuel, tone: "slate" },
    ],
    production: "12,500",
    electricity: "1,250",
    energyPerUnit: "0.10",
  },
  Vithalapur: {
    utilities: [
      { title: "Electricity", value: "1,800", unit: "kWh", icon: Zap, tone: "blue" },
      { title: "Water", value: "1,100", unit: "KL", icon: Droplet, tone: "cyan" },
      { title: "Compressed air", value: "600", unit: "Nm³", icon: Wind, tone: "violet" },
      { title: "Gas", value: "450", unit: "SCM", icon: Flame, tone: "amber" },
      { title: "Diesel", value: "200", unit: "L", icon: Fuel, tone: "slate" },
    ],
    production: "15,000",
    electricity: "1,800",
    energyPerUnit: "0.12",
  },
  Pune: {
    utilities: [
      { title: "Electricity", value: "950", unit: "kWh", icon: Zap, tone: "blue" },
      { title: "Water", value: "700", unit: "KL", icon: Droplet, tone: "cyan" },
      { title: "Compressed air", value: "350", unit: "Nm³", icon: Wind, tone: "violet" },
      { title: "Gas", value: "280", unit: "SCM", icon: Flame, tone: "amber" },
      { title: "Diesel", value: "100", unit: "L", icon: Fuel, tone: "slate" },
    ],
    production: "10,000",
    electricity: "950",
    energyPerUnit: "0.095",
  },
};

export const periods = ["Today", "Week", "Month"];
