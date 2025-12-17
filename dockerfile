FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV FLASK_APP=app.py
ENV FLASK_ENV=production

EXPOSE 5000

CMD ["gunicorn", "-b", "0.0.0.0:5000", "app:app"]


# TO Build the images use "docker-compose build" Note: Do not copy the commas MAKE SURE YOU MAKE dockerfile all small letter AND THE same file name docker-compose.yml
# IF YOU MAKE THE DOCKERFILE ALWAYS USE THIS COMMAND TO START YOUR APP docker-compose up
# NOW YOU CAN VEW IT IN http://localhost:5000