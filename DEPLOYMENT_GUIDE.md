# Deployment & Networking Guide
## Aid Station Resource Management - Operating Systems Project

You have two main ways to run this system depending on your demonstration setup:
1. **Locally on this laptop (via Local Wi-Fi or Mobile Hotspot)**
2. **On the Cloud (Render, Railway, PythonAnywhere, or an instant Public Tunnel)**

---

### Option 1: Running Locally on your Laptop (Recommended for Project Presentation)
Your laptop acts as the **central host server** running the Python multi-threaded engine and the SQLite database (`aid_station.db`).

#### Steps:
1. Open terminal in this folder and start the server:
   ```cmd
   run.bat
   ```
   *(or run `python app.py 5000`)*
2. On this laptop, open your browser and navigate to:
   ```
   http://localhost:5000
   ```
   Log into **Station D** with password: **`AdminOnly1234@`**.
3. **Connecting other laptops, phones, or tablets as Stations A, B, and C:**
   - Make sure the other devices are connected to the **same Wi-Fi or mobile phone hotspot** as your laptop.
   - Find your laptop's local IP address:
     - In PowerShell or Command Prompt, run:
       ```powershell
       ipconfig
       ```
     - Look for **IPv4 Address** under your active Wi-Fi adapter (e.g. `192.168.1.45` or `192.168.43.120`).
   - On your phone or another person's laptop, open their browser and enter:
     ```
     http://192.168.1.45:5000
     ```
     *(replace `192.168.1.45` with your actual IPv4 address)*
   - They will see the **Role Selection Screen**, select **Station A**, **Station B**, or **Station C**, type their name, and submit!
   - On your laptop screen (Station D), you will instantly see their join request and click **Approve**!

---

### Option 2: Instant Public Cloud Tunnel (Easiest way to share online without cloud setup)
If you want anyone anywhere in the world (even on 4G/5G mobile data) to connect without being on your local Wi-Fi:
1. Start your local server: `python app.py 5000`.
2. Open another terminal and run **localtunnel** (zero setup):
   ```bash
   npx localtunnel --port 5000
   ```
   or using **ngrok**:
   ```bash
   ngrok http 5000
   ```
3. It will generate a live public HTTPS link (e.g., `https://aid-station-os.loca.lt`).
4. Send that link to your examiner, professor, or teammates. They can use their smartphones as Station A, B, and C while you control Station D!

---

### Option 3: Full 24/7 Cloud Hosting (Render / Railway)
If you want to host the app 24/7 on the internet:

#### A. Deploying to Render (Free Tier):
1. Push this project folder to your GitHub repository.
2. Sign up at [render.com](https://render.com).
3. Click **New +** $\rightarrow$ **Web Service**.
4. Connect your GitHub repository.
5. Set:
   - **Environment:** `Python 3`
   - **Build Command:** *(leave empty or `pip --version`)*
   - **Start Command:** `python app.py $PORT`
6. Click **Deploy Web Service**.
7. Render gives you a public domain (e.g., `https://aid-station-os.onrender.com`).

#### B. Deploying to PythonAnywhere (Free Tier):
1. Create a free account at [pythonanywhere.com](https://www.pythonanywhere.com).
2. Upload the project files into your Files directory.
3. Open a Bash console and run `python3 app.py 8080`.

---

### 💡 Recommendation for Your Evaluation:
For your course presentation, **Option 1 (Local Wi-Fi / Laptop)** or **Option 2 (ngrok / localtunnel)** is ideal:
- Zero cloud latency.
- Instant response times when demonstrating concurrency and runner rushes.
- The SQLite database file (`aid_station.db`) is right on your machine and you can inspect or export it anytime!
