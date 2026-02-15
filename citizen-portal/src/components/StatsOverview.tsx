import { motion } from "framer-motion";
import { TrendingUp, TrendingDown, FileText, Clock, Activity, CheckCircle2 } from "lucide-react";
import { LineChart, Line, ResponsiveContainer } from "recharts";
import { Card, CardContent } from "@/components/ui/card";

interface StatsOverviewProps {
  reports: any[];
}

const StatsOverview = ({ reports }: StatsOverviewProps) => {
  // Calculate statistics
  const totalReports = reports.length;
  const pendingReports = reports.filter(r => r.status?.toLowerCase() === 'pending').length;
  const inProgressReports = reports.filter(r => r.status?.toLowerCase() === 'in progress' || r.status?.toLowerCase() === 'in_progress').length;
  const resolvedReports = reports.filter(r => r.status?.toLowerCase() === 'resolved').length;

  // Generate mock sparkline data for trends
  const generateSparklineData = () => {
    return Array.from({ length: 7 }, (_, i) => ({
      value: Math.floor(Math.random() * 20) + 10
    }));
  };

  const stats = [
    {
      title: "Total Reports",
      value: totalReports,
      change: "+12%",
      trend: "up",
      icon: FileText,
      color: "from-blue-500 to-indigo-600",
      sparklineColor: "#3b82f6",
      data: generateSparklineData()
    },
    {
      title: "Pending",
      value: pendingReports,
      change: "+8%",
      trend: "up",
      icon: Clock,
      color: "from-yellow-500 to-orange-600",
      sparklineColor: "#eab308",
      data: generateSparklineData()
    },
    {
      title: "In Progress",
      value: inProgressReports,
      change: "-5%",
      trend: "down",
      icon: Activity,
      color: "from-purple-500 to-pink-600",
      sparklineColor: "#a855f7",
      data: generateSparklineData()
    },
    {
      title: "Resolved",
      value: resolvedReports,
      change: "+15%",
      trend: "up",
      icon: CheckCircle2,
      color: "from-emerald-500 to-teal-600",
      sparklineColor: "#10b981",
      data: generateSparklineData()
    }
  ];

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      {stats.map((stat, index) => {
        const Icon = stat.icon;
        const TrendIcon = stat.trend === "up" ? TrendingUp : TrendingDown;
        
        return (
          <motion.div
            key={stat.title}
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: index * 0.1 }}
          >
            <Card className="backdrop-blur-xl bg-white/80 border-white/10 shadow-2xl hover:shadow-3xl transition-all duration-300 overflow-hidden group">
              <CardContent className="p-6">
                {/* Header */}
                <div className="flex items-center justify-between mb-4">
                  <div className={`p-3 rounded-xl bg-gradient-to-br ${stat.color} shadow-lg`}>
                    <Icon className="w-5 h-5 text-white" />
                  </div>
                  <div className={`flex items-center space-x-1 text-xs font-semibold ${
                    stat.trend === 'up' ? 'text-emerald-600' : 'text-red-600'
                  }`}>
                    <TrendIcon className="w-3 h-3" />
                    <span>{stat.change}</span>
                  </div>
                </div>

                {/* Value */}
                <div className="mb-3">
                  <div className="text-3xl font-bold text-slate-900 mb-1">
                    {stat.value}
                  </div>
                  <div className="text-xs font-medium text-slate-500 uppercase tracking-wide">
                    {stat.title}
                  </div>
                </div>

                {/* Sparkline */}
                <div className="h-12 -mx-2 -mb-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={stat.data}>
                      <Line
                        type="monotone"
                        dataKey="value"
                        stroke={stat.sparklineColor}
                        strokeWidth={2}
                        dot={false}
                        animationDuration={1000}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>

                {/* Subtle trend text */}
                <div className="text-xs text-slate-400 mt-2">
                  This week
                </div>
              </CardContent>
            </Card>
          </motion.div>
        );
      })}
    </div>
  );
};

export default StatsOverview;
