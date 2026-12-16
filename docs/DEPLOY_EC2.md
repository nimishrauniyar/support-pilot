# Deploy SupportPilot on Ubuntu EC2

This guide deploys one development-sized SupportPilot stack on an Ubuntu EC2 instance. It is suitable for learning and demos, not a highly available production deployment. AWS eligibility and pricing vary by account and Region, so always confirm the console's current **Free tier eligible** label and your AWS billing page before launching resources.

## 1. Launch the instance

1. In the AWS Console, open **EC2** and choose **Launch instance**.
2. Name the instance `supportpilot`.
3. Choose a current **Ubuntu Server LTS** AMI that the console marks free-tier eligible.
4. Select an instance type marked free-tier eligible in your account and Region.
5. Create or select an SSH key pair and download its `.pem` file. Store it safely; AWS cannot download the private key again.
6. In **Network settings**, enable a public IPv4 address and create a new security group named `supportpilot-sg`.
7. Launch the instance, then copy its public IPv4 address or public DNS name.

## 2. Set the security group

Use the EC2 security group inbound rules below. Replace `YOUR_PUBLIC_IP/32` with the public IP address shown by a service such as `https://checkip.amazonaws.com/`.

| Type | Protocol | Port | Source | Why |
| --- | --- | --- | --- | --- |
| SSH | TCP | 22 | `YOUR_PUBLIC_IP/32` | Administrative access only from your computer. |
| Custom TCP | TCP | 8000 | `YOUR_PUBLIC_IP/32` | The SupportPilot dashboard during development. |

Do **not** add an inbound rule for PostgreSQL port `5432`. The application and parser communicate with PostgreSQL on Docker's internal network, and the host collector uses `127.0.0.1`.

If your public IP changes, update both rules before connecting. Do not use `0.0.0.0/0` for SSH. For a public dashboard, put an authenticated HTTPS reverse proxy in front of the API instead of exposing the development server directly.

## 3. Connect over SSH

On your computer, restrict the private key file and connect as Ubuntu's default user:

```sh
chmod 400 /path/to/supportpilot.pem
ssh -i /path/to/supportpilot.pem ubuntu@EC2_PUBLIC_IP
```

## 4. Install Docker and the collector prerequisites

Run these commands on the EC2 instance. They follow Docker's official Ubuntu repository setup.

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git postgresql-client procps
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Sign out and reconnect so the new group applies, then verify Docker:

```sh
docker run hello-world
docker compose version
```

Membership in the `docker` group effectively grants root-level control of the host. Give it only to trusted administrators.

## 5. Clone and configure SupportPilot

```sh
git clone https://github.com/nimishrauniyar/support-pilot.git
cd support-pilot
cp .env.example .env
chmod 600 .env
```

Edit `.env` and set a strong `POSTGRES_PASSWORD`. Set `GEMINI_API_KEY` only when you want Gemini-backed runbook analysis. Never commit `.env`.

```sh
nano .env
```

## 6. Start and verify the stack

```sh
docker compose up --build -d
docker compose ps
curl http://127.0.0.1:8000/health
```

Expected health response:

```json
{"status":"ok"}
```

From your own computer, open `http://EC2_PUBLIC_IP:8000/`. It works only from the IP address allowed in the security group. On the first run, PostgreSQL initializes its schema from `schema.sql`. The parser service exits successfully when there are no collector reports yet.

Build the runbook index once before using the **Analyze** button:

```sh
docker compose run --rm api python -m rag.index
```

## 7. Install the collection cron job

The collector uses Linux commands (`free -m`) and the PostgreSQL client installed in step 4. Test it first:

```sh
sh collector/collect.sh
docker compose run --rm parser
```

Get the absolute project directory and edit your crontab:

```sh
pwd
crontab -e
```

Add this line, replacing `/home/ubuntu/support-pilot` if your clone is elsewhere:

```cron
*/5 * * * * cd /home/ubuntu/support-pilot && /bin/sh collector/collect.sh >> /home/ubuntu/support-pilot/collector-cron.log 2>&1
```

After a collection run, process new reports with:

```sh
cd /home/ubuntu/support-pilot
docker compose run --rm parser
```

## 8. Operate safely

Useful commands:

```sh
docker compose logs -f api
docker compose logs -f postgres
docker compose down
```

`docker compose down -v` deletes the PostgreSQL and ChromaDB volumes. Use it only for a disposable development environment and only after confirming that no data must be kept.

On an older local Docker installation that provides `docker-compose` instead, replace `docker compose` with `docker-compose`. The EC2 installation above uses the current `docker compose` plugin.
