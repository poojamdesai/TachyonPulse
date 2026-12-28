
const API = "http://127.0.0.1:8000";

let cpuChart;
let memoryChart;

// INITIALIZE CHARTS
function initializeCharts() {

    if (typeof Chart === "undefined") {
        console.error("Chart.js could not be loaded.");
        return;
    }

    const chartOptions = {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: {
            y: {
                beginAtZero: true,
                ticks: {
                    color: "#94a3b8"
                },
                grid: {
                    color: "#263449"
                }
            },
            x: {
                ticks: {
                    color: "#94a3b8"
                },
                grid: {
                    color: "#263449"
                }
            }
        },
        plugins: {
            legend: {
                labels: {
                    color: "#e5e7eb"
                }
            }
        }
    };

    cpuChart = new Chart(
        document.getElementById("cpuChart"),
        {
            type: "line",
            data: {
                labels: [],
                datasets: [{
                    label: "CPU Usage (%)",
                    data: [],
                    borderColor: "#38bdf8",
                    backgroundColor: "rgba(56,189,248,0.15)",
                    fill: true,
                    tension: 0.3
                }]
            },
            options: chartOptions
        }
    );

    memoryChart = new Chart(
        document.getElementById("memoryChart"),
        {
            type: "line",
            data: {
                labels: [],
                datasets: [{
                    label: "Memory Usage (MB)",
                    data: [],
                    borderColor: "#22c55e",
                    backgroundColor: "rgba(34,197,94,0.15)",
                    fill: true,
                    tension: 0.3
                }]
            },
            options: chartOptions
        }
    );
}


// UPDATE CHART DATA
function updateChart(chart, value) {

    if (!chart || !Number.isFinite(Number(value))) {
        return;
    }

    const time = new Date().toLocaleTimeString();

    chart.data.labels.push(time);
    chart.data.datasets[0].data.push(Number(value));

    if (chart.data.labels.length > 20) {
        chart.data.labels.shift();
        chart.data.datasets[0].data.shift();
    }

    chart.update("none");
}


// LIVE DASHBOARD DATA
async function updateDashboard() {

    try {

        const response = await fetch(`${API}/live-stats`);

        if (!response.ok) {
            throw new Error("Unable to fetch live statistics");
        }

        const data = await response.json();

        document.getElementById("status").textContent = "Connected";

        document.getElementById("statusDot")
            .className = "status-dot connected";

        document.getElementById("cpu").textContent =
            `${data.cpu_percent}%`;

        document.getElementById("memory").textContent =
            `${data.memory_mb} MB`;

        updateChart(cpuChart, data.cpu_percent);
        updateChart(memoryChart, data.memory_mb);

    } catch (error) {

        document.getElementById("status").textContent = "Disconnected";

        document.getElementById("statusDot")
            .className = "status-dot disconnected";

        console.error("Dashboard error:", error);
    }
}


// LOAD PROFILE HISTORY
async function loadProfiles() {

    try {

        const response = await fetch(`${API}/profiles`);

        if (!response.ok) {
            throw new Error("Profile loading failed");
        }

        const data = await response.json();

        document.getElementById("profileCount").textContent =
            data.profile_count;

        const list = document.getElementById("profiles");

        list.innerHTML = "";

        if (!data.profiles || data.profiles.length === 0) {

            list.innerHTML = "<li>No profiles available.</li>";
            return;
        }

        data.profiles.forEach(profile => {

            const item = document.createElement("li");

            item.textContent = profile;

            list.appendChild(item);
        });

    } catch (error) {

        console.error("Profile error:", error);

        document.getElementById("profiles").innerHTML =
            "<li>Unable to load profiles.</li>";
    }
}


// LOAD DIFFERENTIAL REPORT
async function loadDifferentialReport() {

    const reportElement = document.getElementById("report");

    try {

        const response = await fetch(`${API}/report`);

        if (!response.ok) {
            throw new Error("Report unavailable");
        }

        const report = await response.json();

        const stack = report.stack_comparison;

        let output = `
TACHYONPULSE DIFFERENTIAL PERFORMANCE REPORT
=============================================

CPU PERFORMANCE

First Profile: ${report.first_profile.cpu_average}%
Second Profile: ${report.second_profile.cpu_average}%
Difference: ${report.difference.cpu}%

MEMORY PERFORMANCE

First Profile: ${report.first_profile.memory_average} MB
Second Profile: ${report.second_profile.memory_average} MB
Difference: ${report.difference.memory} MB

STACK COMPARISON
=============================================
`;

        if (stack && stack.available) {

            output += `
Total Observations: ${stack.total_observations}
Unique Stack Paths: ${stack.unique_stack_paths}

TOP STACK PATHS
`;

            stack.top_stack_paths.forEach((item, index) => {

                output += `
${index + 1}. ${item.stack}
Samples: ${item.samples}
`;
            });

        } else {

            output += stack?.message || "Stack data unavailable.";
        }

        reportElement.textContent = output;

    } catch (error) {

        reportElement.textContent =
            "Unable to load differential report. Check the backend.";

        console.error("Report error:", error);
    }
}


// CPU ACTIVITY TEST
async function runCpuTest() {

    const button = document.getElementById("cpuTestBtn");

    const status = document.getElementById("cpuTestStatus");

    button.disabled = true;
    button.textContent = "Running CPU Test...";

    status.textContent = "CPU workload in progress...";

    try {

        const response = await fetch(`${API}/cpu-test`);

        if (!response.ok) {
            throw new Error("CPU test failed");
        }

        const result = await response.json();

        status.textContent = result.message;

        await updateDashboard();

    } catch (error) {

        status.textContent =
            "CPU test failed. Check whether the backend is running.";

        console.error("CPU test error:", error);

    } finally {

        button.disabled = false;
        button.textContent = "Run CPU Test";
    }
}


// START DASHBOARD
document.addEventListener("DOMContentLoaded", () => {

    initializeCharts();

    document.getElementById("cpuTestBtn")
        .addEventListener("click", runCpuTest);

    updateDashboard();

    loadProfiles();

    loadDifferentialReport();

    setInterval(updateDashboard, 2000);

    setInterval(loadProfiles, 10000);

    setInterval(loadDifferentialReport, 5000);

});
