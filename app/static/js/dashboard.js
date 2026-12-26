/* ResolveDesk — Chart.js Analytics Initializer (Live SQL Data Only) */
(function () {
  "use strict";

  const payloadEl = document.getElementById("analyticsData");
  if (!payloadEl || typeof window.Chart === "undefined") return;

  let data;
  try {
    data = JSON.parse(payloadEl.textContent || "{}");
  } catch (err) {
    return;
  }

  function readChartTheme() {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      isDark: isDark,
      text: isDark ? "#848e9e" : "#5b697c",
      grid: isDark ? "rgba(255, 255, 255, 0.06)" : "#e6ebf1",
      doughnutBorder: isDark ? "#16191f" : "#ffffff",
      barColor: isDark ? "#4a77b5" : "#0f2744",
      submittedLine: isDark ? "#78a5db" : "#0f2744",
      submittedFill: isDark ? "rgba(120, 165, 219, 0.12)" : "rgba(15, 39, 68, 0.07)",
      completedLine: isDark ? "#62b587" : "#0b6b43",
    };
  }

  const STATUS_COLORS = {
    Pending: "#c99449",
    Assigned: "#4a77b5",
    "In Progress": "#5a9fb8",
    Resolved: "#4f9f74",
    Closed: "#667080",
    Reopened: "#c47647",
  };

  let theme = readChartTheme();
  Chart.defaults.font.family = '"IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
  Chart.defaults.color = theme.text;

  const charts = {};

  const statusCanvas = document.getElementById("statusChart");
  if (statusCanvas && data.status_chart) {
    const labels = data.status_chart.labels || [];
    const values = data.status_chart.values || [];
    charts.status = new Chart(statusCanvas, {
      type: "doughnut",
      data: {
        labels: labels,
        datasets: [{
          data: values,
          backgroundColor: labels.map((l) => STATUS_COLORS[l] || "#94a3b8"),
          borderWidth: 2,
          borderColor: theme.doughnutBorder,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              color: theme.text,
              boxWidth: 10,
              boxHeight: 10,
              padding: 12,
              usePointStyle: true,
              pointStyle: "rectRounded",
            },
          },
        },
      },
    });
  }

  const categoryCanvas = document.getElementById("categoryChart");
  if (categoryCanvas && data.category_chart) {
    charts.category = new Chart(categoryCanvas, {
      type: "bar",
      data: {
        labels: data.category_chart.labels || [],
        datasets: [{
          label: "Complaints",
          data: data.category_chart.values || [],
          backgroundColor: theme.barColor,
          borderRadius: 2,
          maxBarThickness: 30,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            grid: { display: false },
            ticks: { color: theme.text, maxRotation: 25, minRotation: 0 },
          },
          y: {
            beginAtZero: true,
            ticks: { color: theme.text, precision: 0 },
            grid: { color: theme.grid },
          },
        },
      },
    });
  }

  const trendCanvas = document.getElementById("trendChart");
  if (trendCanvas && data.trend_chart) {
    charts.trend = new Chart(trendCanvas, {
      type: "line",
      data: {
        labels: data.trend_chart.labels || [],
        datasets: [
          {
            label: "Submitted",
            data: data.trend_chart.submitted || [],
            borderColor: theme.submittedLine,
            backgroundColor: theme.submittedFill,
            fill: true,
            tension: 0.2,
            pointRadius: 3.5,
            borderWidth: 2,
          },
          {
            label: "Resolved / Closed",
            data: data.trend_chart.completed || [],
            borderColor: theme.completedLine,
            backgroundColor: "transparent",
            tension: 0.2,
            pointRadius: 3.5,
            borderWidth: 2,
            borderDash: [5, 3],
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: {
            display: true,
            position: "bottom",
            align: "center",
            labels: {
              color: theme.text,
              boxWidth: 12,
              boxHeight: 10,
              padding: 16,
              usePointStyle: true,
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: theme.text } },
          y: {
            beginAtZero: true,
            ticks: { color: theme.text, precision: 0 },
            grid: { color: theme.grid },
          },
        },
      },
    });
  }

  document.addEventListener("resolvedesk:themechange", function () {
    theme = readChartTheme();
    Chart.defaults.color = theme.text;

    if (charts.status) {
      charts.status.data.datasets[0].borderColor = theme.doughnutBorder;
      charts.status.options.plugins.legend.labels.color = theme.text;
      charts.status.update("none");
    }
    if (charts.category) {
      charts.category.data.datasets[0].backgroundColor = theme.barColor;
      charts.category.options.scales.x.ticks.color = theme.text;
      charts.category.options.scales.y.ticks.color = theme.text;
      charts.category.options.scales.y.grid.color = theme.grid;
      charts.category.update("none");
    }
    if (charts.trend) {
      charts.trend.data.datasets[0].borderColor = theme.submittedLine;
      charts.trend.data.datasets[0].backgroundColor = theme.submittedFill;
      charts.trend.data.datasets[1].borderColor = theme.completedLine;
      charts.trend.options.plugins.legend.labels.color = theme.text;
      charts.trend.options.scales.x.ticks.color = theme.text;
      charts.trend.options.scales.y.ticks.color = theme.text;
      charts.trend.options.scales.y.grid.color = theme.grid;
      charts.trend.update("none");
    }
  });
})();
