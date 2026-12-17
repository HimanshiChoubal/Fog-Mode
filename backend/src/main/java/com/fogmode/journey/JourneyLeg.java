package com.fogmode.journey;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

public class JourneyLeg {

    @NotBlank(message = "Train number is required")
    @Pattern(regexp = "^\\d{5}$", message = "Train number must be 5 digits")
    private String trainNumber;

    @NotBlank(message = "Boarding station is required")
    private String boardStation;

    @NotBlank(message = "Alighting station is required")
    private String alightStation;

    public JourneyLeg() {
    }

    public JourneyLeg(String trainNumber, String boardStation, String alightStation) {
        this.trainNumber = trainNumber;
        this.boardStation = boardStation;
        this.alightStation = alightStation;
    }

    public String getTrainNumber() {
        return trainNumber;
    }

    public void setTrainNumber(String trainNumber) {
        this.trainNumber = trainNumber;
    }

    public String getBoardStation() {
        return boardStation;
    }

    public void setBoardStation(String boardStation) {
        this.boardStation = boardStation;
    }

    public String getAlightStation() {
        return alightStation;
    }

    public void setAlightStation(String alightStation) {
        this.alightStation = alightStation;
    }
}