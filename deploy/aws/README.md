# Putting BioAide on AWS (lowest-cost setup)

One CloudFormation template, `bioaide.yaml`, creates everything:

| Resource | Size | Why |
| --- | --- | --- |
| EC2 server | `t4g.micro` (ARM, 1 GB memory), Amazon Linux 2023 | Runs the website, the back end and PostgreSQL in Docker |
| Disk | 16 GB gp3, encrypted | System, Docker images and the database |
| Public IP address | 1 Elastic IP | A fixed address that survives restarts |
| S3 bucket | Private, encrypted | Uploaded reports and nightly database backups (kept 30 days) |

There is no load balancer, no NAT gateway and no managed database, which are the usual sources
of a large AWS bill. CPU bursting is set to "standard", so the server can never bill extra for CPU.

## Create it

1. Sign in to the AWS console and pick the region **Asia Pacific (Mumbai) ap-south-1** (top right).
2. Open **CloudFormation** → **Create stack** → **With new resources (standard)**.
3. Choose **Upload a template file** and upload `bioaide.yaml` from this folder. Press **Next**.
4. Fill in the form:
   - **Stack name:** `bioaide`
   - **AdminEmail / AdminPassword:** the first login for Office login.
   - **GitHubToken:** leave empty if the repository is public. If it is private, create a
     fine-grained GitHub token with read-only "Contents" access to this one repository and paste it.
   - Leave the rest as they are.
5. Press **Next**, tick **"I acknowledge that AWS CloudFormation might create IAM resources"**,
   then **Submit**.
6. Wait for the stack status **CREATE_COMPLETE** (about 3 minutes), then wait about 10 more minutes
   while the server installs and builds the system.
7. Open the **Outputs** tab and click **WebsiteAddress**. Press **Office login**.
8. After the first login, open **Users**, edit your own user and set a new password.

## Important limits of this setup

- **No encryption until a domain is set.** Without a domain the site runs on plain `http://`, so
  passwords and patient data travel unencrypted. Add a domain (next section) before entering
  anything real.
- **One server.** If it fails, the system is down until it is restarted or rebuilt, and data since
  the last nightly backup can be lost.
- **Admin password in server settings.** The first admin password is passed to the server at
  creation and can be read by anyone with access to this AWS account. Change it after first login.

## Put it on a domain with https

1. At your domain provider, add an **A record** for the domain (for example `uat.yourclinic.in`)
   pointing to the server's IP address. The address is on the stack's **Outputs** tab.
2. In Session Manager on the server:

```bash
sudo sh -c 'cd /opt/bioaide && git pull && ./deploy/set-domain.sh uat.yourclinic.in'
```

The site then runs on `https://` with a free certificate that renews itself. The data is not
touched. Keep **AllowedCidr** at `0.0.0.0/0`: the certificate authority must be able to reach the
server to confirm the domain.

## Day-to-day

Open a terminal on the server without SSH: **EC2** → select the `bioaide` instance → **Connect** →
**Session Manager** → **Connect**. Then:

```bash
sudo tail -n 30 /var/log/bioaide-setup.log     # how the first-time setup went
cd /opt/bioaide && sudo docker compose ps      # are the three services running?
sudo /opt/bioaide/deploy/update.sh             # backup, then update to the latest code on GitHub
sudo /opt/bioaide/deploy/backup.sh             # take a database backup now
```

Backups run every night at 02:00 India time and land in the bucket under `backups/`.

### Restore a backup

```bash
cd /opt/bioaide
BUCKET=$(grep '^S3_BUCKET=' .env | cut -d= -f2-)
aws s3 ls s3://$BUCKET/backups/                       # pick a file
aws s3 cp s3://$BUCKET/backups/FILE.sql.gz /tmp/restore.sql.gz
sudo docker compose stop backend
sudo docker compose exec -T db psql -U bioaide -d postgres -c "DROP DATABASE bioaide" -c "CREATE DATABASE bioaide OWNER bioaide"
gunzip -c /tmp/restore.sql.gz | sudo docker compose exec -T db psql -U bioaide -d bioaide
sudo docker compose start backend
```

## Stop paying

- **Pause:** stop the EC2 instance. The server charge stops; the disk and the IP address still cost
  a little.
- **Remove everything:** delete the `bioaide` stack in CloudFormation. The S3 bucket is kept on
  purpose so reports and backups are not lost; empty and delete it by hand if you want it gone.

## Set a spending alarm

In **Billing and Cost Management** → **Budgets**, create a monthly cost budget (for example USD 15)
with an email alert. It takes two minutes and catches surprises early.
