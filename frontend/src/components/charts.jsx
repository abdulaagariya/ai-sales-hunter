import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { cssColor } from "../lib/theme";

const tooltipStyle = () => ({
  contentStyle: { background: cssColor("surface2"), border: `1px solid ${cssColor("line")}`, borderRadius: 8, fontSize: 12 },
  labelStyle: { color: cssColor("strong") },
  itemStyle: { color: cssColor("ink") },
  cursor: { fill: cssColor("line", 0.4) },
});

const axis = () => ({ stroke: cssColor("muted"), fontSize: 11, tickLine: false, axisLine: false });

export function HBar({ data, height = 260, color = "brand" }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16, top: 4, bottom: 4 }}>
        <CartesianGrid horizontal={false} stroke={cssColor("line", 0.5)} />
        <XAxis type="number" allowDecimals={false} {...axis()} />
        <YAxis type="category" dataKey="name" width={150} {...axis()} />
        <Tooltip {...tooltipStyle()} />
        <Bar dataKey="value" name="Count" fill={cssColor(color)} radius={[0, 4, 4, 0]} maxBarSize={22} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function VBar({ data, height = 240, dataKey = "value", xKey = "name", color = "brand", name = "Count", interval = 0 }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: -16, right: 8, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={cssColor("line", 0.5)} />
        <XAxis dataKey={xKey} {...axis()} interval={interval} minTickGap={8} />
        <YAxis allowDecimals={false} {...axis()} />
        <Tooltip {...tooltipStyle()} />
        <Bar dataKey={dataKey} name={name} fill={cssColor(color)} radius={[4, 4, 0, 0]} maxBarSize={36} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Businesses added per day, as bars. */
export function DailyBars({ data, height = 220 }) {
  return <VBar data={data} xKey="label" dataKey="count" name="Businesses added" height={height} interval="preserveStartEnd" />;
}

export function Donut({ data, height = 220 }) {
  const total = data.reduce((s, d) => s + d.value, 0);
  return (
    <div className="relative">
      <ResponsiveContainer width="100%" height={height}>
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="88%" paddingAngle={2} stroke="none">
            {data.map((d) => <Cell key={d.name} fill={cssColor(d.color || "brand")} />)}
          </Pie>
          <Tooltip {...tooltipStyle()} />
        </PieChart>
      </ResponsiveContainer>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
        <div className="text-2xl font-semibold text-strong">{total.toLocaleString()}</div>
        <div className="text-xs text-muted">scored leads</div>
      </div>
    </div>
  );
}
