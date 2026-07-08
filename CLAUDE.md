# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

FastAPI application that fetches random images from Unsplash API and stores metadata in AWS S3. Includes hourly scheduled tasks via APScheduler.

## Running the Application

```bash
cd app
uvicorn main:app --reload
```

## Environment Variables

Required in `.env` file or environment:
- `UNSPLASH_CLIENT_ID` - Unsplash API key
- `AWS_ACCESS_KEY_ID` - AWS credentials
- `AWS_SECRET_ACCESS_KEY` - AWS credentials
- `S3_BUCKET_NAME` - Target S3 bucket
- `AWS_REGION` (optional, defaults to `us-east-1`)

## Dependencies

FastAPI, uvicorn, httpx, boto3, APScheduler, python-dotenv

## Key Files

- `app/main.py` - Single-file application containing all endpoints and scheduled task logic
