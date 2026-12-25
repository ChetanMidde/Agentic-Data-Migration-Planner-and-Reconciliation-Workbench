import { Bar, BarChart, CartesianGrid, LabelList, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const INK = { fontSize: 12, fill: 'var(--muted-foreground)' }
const axis = { tick: INK, tickLine: false, axisLine: { stroke: 'var(--border)' } }
const tooltip = {
  cursor: { fill: 'var(--muted)' },
  contentStyle: { borderRadius: 8, borderColor: 'var(--border)', fontSize: 12, color: 'var(--foreground)' },
  itemStyle: { color: 'var(--foreground)' },
}
const legend = (value: string) => <span style={{ color: 'var(--muted-foreground)', fontSize: 12 }}>{value}</span>

export function CountBars({ data, name }: { data: { label: string; count: number }[]; name: string }) {
  const sorted = [...data].sort((a, b) => b.count - a.count)
  return (
    <ResponsiveContainer width="100%" height={sorted.length * 38 + 16}>
      <BarChart data={sorted} layout="vertical" margin={{ left: 0, right: 36, top: 4, bottom: 4 }} accessibilityLayer>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="label" width={138} {...axis} />
        <Tooltip {...tooltip} />
        <Bar dataKey="count" name={name} fill="var(--chart-1)" barSize={18} radius={[0, 4, 4, 0]} isAnimationActive={false}>
          <LabelList dataKey="count" position="right" style={{ fontSize: 12, fill: 'var(--foreground)' }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function OutcomeBars({ data }: { data: { label: string; Inserted: number; Rejected: number; Duplicates: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={data.length * 44 + 72}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 16, top: 4, bottom: 4 }} accessibilityLayer>
        <CartesianGrid horizontal={false} stroke="var(--border)" />
        <XAxis type="number" allowDecimals={false} {...axis} />
        <YAxis type="category" dataKey="label" width={138} {...axis} />
        <Tooltip {...tooltip} />
        <Legend itemSorter={null} formatter={legend} iconType="square" iconSize={10} />
        {(['Inserted', 'Rejected', 'Duplicates'] as const).map((key, i) => (
          <Bar key={key} dataKey={key} stackId="a" fill={`var(--chart-${i + 1})`} stroke="var(--card)" strokeWidth={2} barSize={22} isAnimationActive={false} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  )
}

export function ExpectedActualBars({ data }: { data: { label: string; Expected: number; Actual: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={data} margin={{ left: 0, right: 8, top: 20, bottom: 4 }} barGap={2} accessibilityLayer>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" {...axis} />
        <YAxis allowDecimals={false} width={40} {...axis} />
        <Tooltip {...tooltip} />
        <Legend itemSorter={null} formatter={legend} iconType="square" iconSize={10} />
        {(['Expected', 'Actual'] as const).map((key, i) => (
          <Bar key={key} dataKey={key} fill={`var(--chart-${i + 1})`} barSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false}>
            <LabelList dataKey={key} position="top" style={{ fontSize: 12, fill: 'var(--foreground)' }} />
          </Bar>
        ))}
      </BarChart>
    </ResponsiveContainer>
  )
}
